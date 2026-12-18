"""Offline regression for stale settings, audio post and machine-readable checks."""
import contextlib
import copy
import io
import json
import math
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile
import types
import unittest
import wave
from unittest.mock import Mock, patch

from notetofilm_cli.cli import main
from notetofilm_cli.compose import compose
from notetofilm_cli.errors import NTFError
from notetofilm_cli.inspection import inspect_media
from notetofilm_cli.io import atomic_json
from notetofilm_cli.project import init_project
from notetofilm_cli.runner import run
from notetofilm_cli.workflow import action_request, make_plan, save_plan, status


class PlanFreshnessTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.project=init_project(Path(self.tmp.name)/'project','Fixture')
        self.project.put_storyboard({'scenes':[{'id':'s1','narration':'Fixture speech','visual_type':'video',
            'video_mode':'text_to_video','visual_prompt':'Fixture'}]})
        save_plan(self.project,make_plan(self.project))
    def settings(self,*args):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(['settings',str(self.project.root),*args]),0)
    def test_voice_change_stops_new_work_before_any_attempt(self):
        self.settings('--voice','zh-CN-YunxiNeural')
        self.assertEqual(status(self.project)['stale_action_ids'],['s1.audio'])
        with self.assertRaises(NTFError) as error:run(self.project,kind='audio')
        self.assertEqual(error.exception.code,'stale_plan')
        self.assertFalse(self.project.state['attempts'])
        save_plan(self.project,make_plan(self.project))
        action=next(a for a in self.project.plan['actions'] if a['kind']=='audio')
        self.assertEqual(action_request(self.project,action)['voice'],'zh-CN-YunxiNeural')
        self.assertTrue(status(self.project)['plan_current'])
    def test_output_change_only_stales_composition(self):
        self.settings('--width','640')
        self.assertEqual(status(self.project)['stale_action_ids'],['film.compose'])
    def test_old_remote_job_can_still_be_polled(self):
        adapter=types.SimpleNamespace(submit=Mock(return_value={'status':'submitted','job':{'remote_id':'fixture-job'}}),
            poll=Mock(side_effect=lambda job:{'status':'submitted','job':job}))
        with patch('notetofilm_cli.config.resolve_route',return_value={'model':'fixture','adapter':'fixture','connection':{}}), patch('notetofilm_cli.capabilities.check_request'), patch('notetofilm_cli.adapters.get_adapter',return_value=adapter):
            run(self.project,kind='video',submit_only=True)
            self.settings('--video-route','changed-fixture-route')
            save_plan(self.project,make_plan(self.project))
            result=run(self.project,kind='video',poll_only=True)
        self.assertEqual(adapter.submit.call_count,1)
        self.assertEqual(adapter.poll.call_count,1)
        self.assertEqual(result['new_actions_started'],0)


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg required')
class AudioDeliveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=blue:s=160x90','-frames:v','1','-y',str(self.root/'still.png')],check=True)
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','sine=frequency=440:duration=1.2','-y',str(self.root/'tone.wav')],check=True)
        self.manifest={'output':{'width':160,'height':90,'fps':10},'scenes':[{'id':'silent','audio_policy':'silent',
            'duration_seconds':4,'visuals':[{'path':'still.png'}]}],
            'background_audio':{'path':'tone.wav','volume':.5,'start_seconds':1,'duration_seconds':2.5,
                'loop':True,'fade_in_seconds':.2,'fade_out_seconds':.5}}
    def rms(self,path,start,duration):
        raw=subprocess.run(['ffmpeg','-v','error','-ss',str(start),'-i',str(path),'-t',str(duration),'-vn','-ac','1','-ar','48000','-f','s16le','-'],capture_output=True,check=True).stdout
        values=struct.unpack('<'+'h'*(len(raw)//2),raw)
        return (sum(v*v for v in values)/len(values))**.5
    def test_background_start_loop_and_fade_leave_expected_silence(self):
        result=compose(self.root,self.manifest,self.root/'with-background')
        self.assertLess(self.rms(result['video_path'],.2,.2),5)
        self.assertGreater(self.rms(result['video_path'],1.5,.2),500)
        self.assertGreater(self.rms(result['video_path'],2.7,.2),500)
        self.assertLess(self.rms(result['video_path'],3.7,.2),5)
        self.assertAlmostEqual(result['duration_seconds'],4,delta=.05)
    def test_short_background_requires_explicit_loop(self):
        self.manifest['background_audio']['loop']=False
        with self.assertRaises(NTFError) as error:compose(self.root,self.manifest,self.root/'too-short',render=False)
        self.assertEqual(error.exception.code,'background_audio_short')
    def test_normalization_and_structured_media_acceptance(self):
        self.manifest['output'].update(audio_loudness_lufs=-20,audio_true_peak_db=-2)
        result=compose(self.root,self.manifest,self.root/'normalized')
        inspected=inspect_media(result['video_path'],decode=True,expected_width=160,expected_height=90,
            expected_fps=10,expected_duration=4,expect_audio=True,audio_check=True,
            expected_loudness_lufs=-20,loudness_tolerance=2)
        self.assertTrue(inspected['verification']['passed'])
        self.assertAlmostEqual(inspected['audio_loudness']['integrated_lufs'],-20,delta=2)
    def call_inspect(self,*args):
        stdout=io.StringIO()
        with contextlib.redirect_stdout(stdout):code=main(['inspect',*map(str,args)])
        return code,json.loads(stdout.getvalue())
    def test_failed_specs_and_silent_audio_return_nonzero(self):
        code,result=self.call_inspect(self.root/'still.png','--expect-width','320')
        self.assertEqual(code,2);self.assertFalse(result['verification']['passed'])
        silence=self.root/'silence.wav'
        with wave.open(str(silence),'wb') as f:
            f.setparams((1,2,48000,0,'NONE','not compressed'));f.writeframes(b'\0\0'*24000)
        code,result=self.call_inspect(silence,'--audio-check')
        self.assertEqual(code,2)
        self.assertTrue(any(c['name']=='mean_volume_dbfs' and not c['passed'] for c in result['verification']['checks']))
    def test_clipped_audio_returns_nonzero(self):
        clipped=self.root/'clipped.wav'
        with wave.open(str(clipped),'wb') as f:
            f.setparams((1,2,48000,0,'NONE','not compressed'));f.writeframes(struct.pack('<h',32767)*24000)
        code,result=self.call_inspect(clipped,'--audio-check')
        self.assertEqual(code,2)
        self.assertTrue(any(c['name']=='max_volume_dbfs' and not c['passed'] for c in result['verification']['checks']))

@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg required')
class BackgroundLayerTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=blue:s=160x90','-frames:v','1','-y',str(self.root/'still.png')],check=True)
        for name,frequency,duration in (('voice',880,1.0),('music',220,1.5),('room',110,1.0)):
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i',f'sine=frequency={frequency}:duration={duration}','-y',
                            str(self.root/f'{name}.wav')],check=True)
        # Narration plays 1.5–2.5 s; music starts at 0.5 s and dips 20 dB under the narration.
        self.manifest={'output':{'width':160,'height':90,'fps':10},'scenes':[{'id':'s1','duration_seconds':4,
            'visuals':[{'path':'still.png'}],'audio':{'path':'voice.wav','start_seconds':1.5}}],
            'background_audio':[{'path':'music.wav','volume':.5,'loop':True,'start_seconds':.5,
                                 'duck':{'db':-20,'ramp_seconds':.2}},
                                {'path':'room.wav','volume':.1,'loop':True}]}
    rms=AudioDeliveryTests.rms
    def test_layers_mix_duck_under_narration_and_write_stems(self):
        result=compose(self.root,self.manifest,self.root/'layers',stems=True)
        stems={stem['name']:stem['path'] for stem in result['stems']}
        self.assertEqual(sorted(stems),['background-01','background-02','voice'])
        music=stems['background-01']
        self.assertLess(self.rms(music,.1,.2),5)
        before,ducked,after=self.rms(music,.8,.3),self.rms(music,1.8,.4),self.rms(music,3.0,.3)
        self.assertGreater(before,1000)
        self.assertLess(ducked,before*.2)
        self.assertGreater(after,before*.8)
        self.assertGreater(self.rms(stems['background-02'],.2,.3),100)
        self.assertGreater(self.rms(stems['voice'],1.8,.4),1000)
        self.assertLess(self.rms(stems['voice'],.5,.3),5)
        self.assertGreater(self.rms(result['video_path'],1.8,.4),1000)
        timeline=json.loads(Path(result['timeline_path']).read_text(encoding='utf-8'))
        self.assertEqual(timeline['background_audio'][0]['duck']['windows'],[[1.5,2.5]])
        self.assertIsNone(timeline['background_audio'][1]['duck'])
    def test_single_object_keeps_its_planned_shape(self):
        self.manifest['background_audio']={'path':'room.wav','volume':.2,'loop':True}
        result=compose(self.root,self.manifest,self.root/'single',render=False)
        timeline=json.loads(Path(result['timeline_path']).read_text(encoding='utf-8'))
        self.assertIsInstance(timeline['background_audio'],dict)
        self.assertIsNone(timeline['background_audio']['duck'])
        self.assertNotIn('stems',result)
    def test_duck_envelope_moves_in_small_steps(self):
        # eval=frame keeps one gain for a whole frame; with the decoder's frames a 0.2 s ramp took three jumps of up to 10 dB.
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','sine=frequency=1000:duration=4','-y',str(self.root/'tone.wav')],check=True)
        self.manifest['background_audio']=[{'path':'tone.wav','volume':.5,'duck':{'db':-20,'ramp_seconds':.2}}]
        result=compose(self.root,self.manifest,self.root/'ramp',stems=True)
        raw=subprocess.run(['ffmpeg','-v','error','-ss','1.25','-i',result['stems'][1]['path'],'-t','0.5','-ac','1','-ar','48000',
                            '-f','s16le','-'],capture_output=True,check=True).stdout
        # Levels per millisecond: a linear ramp is steepest in dB at its bottom, under 0.4 dB per millisecond here.
        levels=[20*math.log10(max(1,(sum(v*v for v in values)/len(values))**.5)) for values in struct.iter_unpack('<'+'h'*48,raw)]
        self.assertLess(max(abs(b-a) for a,b in zip(levels,levels[1:])),1.5)
    def test_envelope_frames_are_cut_only_for_ducked_layers(self):
        from notetofilm_cli import audio_post
        duck={'db':-20,'ramp_seconds':.2,'merge_gap_seconds':1.5,'windows':[[1.5,2.5]]}
        layer={'path':'music.wav','start_seconds':0.,'trim_start':0.,'duration_seconds':4.,'loop':False,'volume':.5,
               'fade_in_seconds':0.,'fade_out_seconds':0.,'duck':duck,'metadata':{}}
        filters=audio_post.final_audio_arguments({},[layer,{**layer,'duck':None}],4)[1].split(';')
        self.assertIn(f"asetnsamples=n={audio_post.ENVELOPE_SAMPLES},volume='0.50000*(1-0.90000*",filters[0])
        self.assertIn(',volume=0.5,adelay=',filters[1]);self.assertNotIn('asetnsamples',filters[1])
    def test_invalid_layers_name_the_layer(self):
        cases=[([],'1 to 8'),([{'path':'room.wav','loop':True}]*9,'1 to 8'),
               ([{'path':'room.wav','loop':True,'duck':{'db':3}}],'background_audio[0]'),
               ([{'path':'room.wav','loop':True},{'path':'room.wav','loop':True,'duck':{'ramp':.5}}],'background_audio[1]'),
               ([{'path':'room.wav','loop':True,'duck':{'ramp_seconds':0}}],'ramp_seconds'),
               ([{'path':'room.wav','loop':True,'ducn':{'db':-20}}],'unknown field ducn; did you mean duck?'),
               ([{'path':'room.wav','loop':True,'fade_in_second':.2}],'did you mean fade_in_seconds?'),
               ([{'path':'room.wav','loop':True,'Volume':.2}],'did you mean volume?')]
        for index,(layers,message) in enumerate(cases):
            with self.subTest(index=index):
                self.manifest['background_audio']=layers
                with self.assertRaises(NTFError) as error:
                    compose(self.root,self.manifest,self.root/f'invalid-{index}',render=False)
                self.assertEqual(error.exception.code,'background_audio_invalid')
                self.assertIn(message,str(error.exception))
    def test_asset_metadata_on_a_resolved_layer_is_not_a_misspelling(self):
        # After selection is resolved a layer carries the asset's own metadata, whose names are not mix fields.
        from notetofilm_cli.audio_post import plan_background
        project=init_project(self.root/'project-resolved','Fixture')
        music=project.import_asset(self.root/'music.wav','audio','film.music')
        resolved=project.resolve([{'selection':'film.music','volume':.2,'duck':{'db':-10}}])
        layer=resolved[0]
        self.assertEqual((layer['asset_id'],layer['has_audio']),(music['id'],True))
        planned=plan_background(project.root,layer,4,{})
        self.assertEqual((planned['duck']['db'],planned['volume']),(-10,.2))
        planned=plan_background(project.root,{**layer,'note':'room tone'},4,{})   # other keys stay the author's business
        self.assertTrue(Path(planned['path']).is_file())
    def call(self,*args):
        stderr=io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(stderr):code=main([*map(str,args)])
        return code,stderr.getvalue()
    def test_settings_refuses_per_field_updates_on_a_layer_list(self):
        project=init_project(self.root/'project','Fixture')
        document=json.loads((project.root/'project.json').read_text(encoding='utf-8'))
        document['background_audio']=[{'asset_id':'a'},{'asset_id':'b'}]
        atomic_json(project.root/'project.json',document)
        code,stderr=self.call('settings',project.root,'--background-volume','0.2')
        self.assertEqual(code,2);self.assertIn('settings_parameters',stderr)
        self.assertEqual(json.loads((project.root/'project.json').read_text(encoding='utf-8'))['background_audio'],document['background_audio'])
        code,stderr=self.call('compose',project.root,'--manifest',self.root/'missing.json','--plan-only','--stems')
        self.assertEqual(code,2);self.assertIn('compose_parameters',stderr)
    def test_settings_selection_keeps_a_layer_list_until_it_is_removed(self):
        project=init_project(self.root/'project-list','Fixture')
        document=json.loads((project.root/'project.json').read_text(encoding='utf-8'))
        document['background_audio']=[{'asset_id':'a','duck':{'db':-10}},{'asset_id':'b'}]
        atomic_json(project.root/'project.json',document)
        code,stderr=self.call('settings',project.root,'--background-audio','a')
        self.assertEqual(code,2);self.assertIn('settings_parameters',stderr);self.assertIn('--no-background-audio',stderr)
        self.assertEqual(json.loads((project.root/'project.json').read_text(encoding='utf-8'))['background_audio'],document['background_audio'])
        asset=project.import_asset(self.root/'room.wav','audio')
        self.assertEqual(self.call('settings',project.root,'--no-background-audio')[0],0)
        code,stderr=self.call('settings',project.root,'--background-audio',asset['id'])
        self.assertEqual(code,0,stderr)
        self.assertEqual(json.loads((project.root/'project.json').read_text(encoding='utf-8'))['background_audio'],{'asset_id':asset['id']})

class InstallInfoTests(unittest.TestCase):
    def test_web_metadata_without_sync_api_does_not_pass(self):
        # 独立程序可能保留 Playwright 的版本信息，却没有网页渲染所用的模块。
        stdout = io.StringIO()
        with patch('importlib.metadata.version', return_value='1.0'), \
                patch.dict('sys.modules', {'playwright.sync_api': None}), \
                contextlib.redirect_stdout(stdout):
            code = main(['install-info', '--require-web'])
        result = json.loads(stdout.getvalue())
        self.assertIsNone(result['web_rendering']['playwright'])
        self.assertFalse(result['verification']['passed'])
        self.assertEqual(code, 2)

    def test_require_web_reports_playwright_and_ffmpeg(self):
        api = types.SimpleNamespace(sync_playwright=Mock())
        stdout = io.StringIO()
        with patch('importlib.metadata.version', return_value='1.0'), \
                patch.dict('sys.modules', {'playwright.sync_api': api}), \
                contextlib.redirect_stdout(stdout):
            code = main(['install-info', '--require-web'])
        result = json.loads(stdout.getvalue())
        self.assertEqual(result['web_rendering']['playwright'], '1.0')
        expected = bool(shutil.which('ffmpeg'))
        self.assertEqual(result['verification']['checks'], [{'name': 'web_dependencies', 'passed': expected}])
        self.assertEqual(code, 0 if expected else 2)
        api.sync_playwright.assert_not_called()

if __name__=='__main__':unittest.main()

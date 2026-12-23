"""从正式源码包安装实际 CLI 与 Skill，移走源码后完成离线制片。"""

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile


ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('ntf_source_delivery_package', ROOT / 'scripts/package.py')
packager = importlib.util.module_from_spec(spec)
spec.loader.exec_module(packager)


class SourceDeliveryTests(unittest.TestCase):
    def execute(self, *args):
        environment = os.environ.copy()
        for name in ('PYTHONPATH', 'PYTHONHOME'):
            environment.pop(name, None)
        result = subprocess.run([str(arg) for arg in args], cwd=self.directory,
                                env=environment, capture_output=True, text=True, timeout=90)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout

    @unittest.skipIf(os.name == 'nt', '独立运行验收当前覆盖 POSIX 启动器')
    def test_archive_installs_real_skills_and_composes_without_source(self):
        with tempfile.TemporaryDirectory(prefix='ntf-source-delivery-') as temporary:
            self.directory = Path(temporary).resolve()
            archive = self.directory / 'delivery.zip'
            if (ROOT / '.git').exists():
                components = [path.relative_to(ROOT).as_posix() for path in packager.included_files(ROOT)]
                ignored = subprocess.run(['git', 'check-ignore', '--stdin'], cwd=ROOT,
                                         input='\n'.join(components) + '\n',
                                         capture_output=True, text=True, timeout=20)
                self.assertEqual(ignored.returncode, 1, ignored.stdout + ignored.stderr)
            packager.build(ROOT, archive)
            with zipfile.ZipFile(archive) as source_zip:
                names = {Path(name).relative_to('notetofilm-cli').as_posix()
                         for name in source_zip.namelist()}
                self.assertIn('runtime/notetofilm_cli/cli.py', names)
                self.assertIn('runtime/notetofilm_cli/data/compare.html', names)
                self.assertIn('.agents/skills/notetofilm-compose/assets/code-animation/locator-score.py', names)
                self.assertIn('scripts/check_cli.py', names)
                self.assertIn('configs/company.example.json', names)
                self.assertIn('tests/cli/test_source_delivery.py', names)
                self.assertEqual(sum(name.endswith('/SKILL.md') for name in names), 7)
                self.assertFalse(any(name.startswith(('app/', 'local/', 'data/', 'config/')) for name in names))
                self.assertFalse({'requirements.txt', 'scripts/check_tests.py', 'scripts/migrate_config.py'} & names)
                source_zip.extractall(self.directory)
            source = self.directory / 'notetofilm-cli'
            self.assertFalse((source / 'local').exists())
            self.execute(sys.executable, source / 'scripts/ntf.py', '--help')
            self.execute(sys.executable, source / 'scripts/sync_skill_references.py', '--check')

            installed = json.loads(self.execute(
                sys.executable, source / 'scripts/install.py',
                '--skills-dir', self.directory / 'installed skills',
                '--runtime-dir', self.directory / 'installed runtime',
                '--bin-dir', self.directory / 'user bin',
            ))
            command = installed['ntf_command']
            self.assertEqual(len(installed['skills']), 7)
            self.execute(command, 'init', self.directory / 'project', '--title', 'Offline delivery')
            self.execute(sys.executable, source / 'examples/create_media_fixture.py',
                         '--output', self.directory / 'project')
            project = self.directory / 'project'
            manifest_path = project / 'compose.json'
            self.assertEqual(json.loads(manifest_path.read_text())['output']['subtitles_mode'], 'sidecar')
            originals = {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                         for path in (project / 'assets').iterdir() if path.is_file()}

            # 移动后保持原源码路径不存在，启动器和媒体处理只能使用安装包。
            source.rename(self.directory / 'source-moved-away')
            self.assertFalse(source.exists())
            version = self.execute(command, '--version').strip()
            self.assertEqual(version, f"NoteToFilm CLI {installed['version']}")
            self.assertEqual(installed['plugin'], 'notetofilm-cli')
            self.assertEqual(installed['python_module_argv'][-1], 'notetofilm_cli')
            interpreter = installed['python_module_argv'][0]
            information = json.loads(self.execute(command, 'install-info'))
            self.assertEqual(Path(information['package']).name, 'notetofilm_cli')
            for module in ('notetofilm_local', 'notetofilm_local.cli'):
                self.assertEqual(json.loads(self.execute(interpreter, '-I', '-m', module, 'install-info')), information)
            self.execute(interpreter, '-I', '-c', '''
from importlib.metadata import version
from notetofilm_cli import __version__
from notetofilm_local.project import Project as OldProject
from notetofilm_cli.project import Project
from notetofilm_cli.errors import NTFError
from notetofilm_local.errors import NTFError as OldError
import notetofilm_local.adapters.edge_tts as old_audio
import notetofilm_cli.adapters.edge_tts as new_audio
assert version("notetofilm-cli") == __version__
assert OldProject is Project and NTFError is OldError and old_audio is new_audio
''')
            shortcut = Path(installed['bin_command'])
            self.assertEqual(shortcut, self.directory / 'user bin' / 'ntf')
            self.assertTrue(shortcut.samefile(command))
            self.assertEqual(json.loads(self.execute(*installed['python_module_argv'], 'install-info')), information)
            environment = dict(os.environ, PATH=str(shortcut.parent) + os.pathsep + os.environ['PATH'])
            from_path = subprocess.run(['ntf', 'install-info'], env=environment, cwd=self.directory,
                                       check=True, capture_output=True, text=True)
            self.assertEqual(json.loads(from_path.stdout), information)
            self.assertTrue(Path(information['package']).is_relative_to(Path(installed['runtime_dir'])))
            self.assertIsNone(information['edge_tts'])
            for name in installed['skills']:
                skill = Path(installed['skills_dir']) / name
                text = (skill / 'references/runtime.md').read_text()
                locator = json.loads(re.search(r'```json\n(.*?)\n```', text, re.DOTALL).group(1))
                self.assertEqual(locator['ntf_command'], command)
                self.assertEqual(locator['python_module_argv'], installed['python_module_argv'])
                self.assertEqual(set(locator['skill_locations']), set(installed['skills']))
                self.assertTrue(all((Path(path) / 'SKILL.md').is_file()
                                    for path in locator['skill_locations'].values()))
                self.assertNotIn('local/bin/ntf', text)
            for relative in ('notetofilm-direct/references/routes/investment.md',
                             'notetofilm-direct/references/commercial-example.md',
                             'notetofilm-compose/references/review/focus.md',
                             'notetofilm-compose/references/shot-examples.md',
                             'notetofilm-workflow/assets/handoff.template.md'):
                self.assertEqual((Path(installed['skills_dir']) / relative).read_bytes(),
                                 (ROOT / '.agents/skills' / relative).read_bytes(), relative)

            # 入口、同目录的绘制模块和可直接查看的预览都要随 Skill 安装。
            for folder in ('code-animation', 'shot-previews'):
                relative = Path('notetofilm-compose/assets') / folder
                original = ROOT / '.agents/skills' / relative
                installed_assets = Path(installed['skills_dir']) / relative
                for asset in original.iterdir():
                    if asset.suffix in ('.html', '.js', '.gif'):
                        self.assertEqual((installed_assets / asset.name).read_bytes(), asset.read_bytes(), asset.name)

            rendered = json.loads(self.execute(command, 'compose', project, '--manifest', manifest_path))
            trace = json.loads(self.execute(command, 'trace', project, '--render', rendered['id'], '--at', '0.5'))
            self.assertTrue(trace['rendered'])
            self.assertEqual(trace['edit_manifest'], {'path': 'compose.json', 'exists': True})
            still, = trace['scenes']
            self.assertEqual(still['visuals'][0]['path'], 'assets/fixture-image.png')
            self.assertEqual(still['audio']['path'], 'assets/fixture-tone-a.wav')
            self.assertEqual(still['subtitles']['path'], 'assets/fixture-captions.srt')
            video = project / rendered['video_path']
            self.assertTrue(video.is_file())
            inspected = json.loads(self.execute(
                command, 'inspect', video, '--decode', '--expect-width', '640',
                '--expect-height', '360', '--expect-fps', '15',
                '--expect-duration', '4.6', '--expect-audio', 'yes',
            ))
            self.assertTrue(inspected['verification']['passed'])
            self.assertEqual(inspected['full_decode'], 'passed')
            self.assertTrue(json.loads(self.execute(command, 'status', project))['complete'])
            self.execute(command, 'preview', project, '--video', video, '--output', self.directory / 'review')
            self.assertTrue((self.directory / 'review/review.html').is_file())
            self.assertEqual(originals, {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                                        for path in (project / 'assets').iterdir() if path.is_file()})


if __name__ == '__main__':
    unittest.main()

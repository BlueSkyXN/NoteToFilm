"""兼容旧 Python 导入。所有实现、类型和运行状态由 notetofilm_cli 提供。"""

from importlib import import_module
from importlib.util import find_spec, spec_from_loader
import sys

from notetofilm_cli import __version__


class _LegacyImports:
    """只在显式使用旧包时，将旧子模块名转到对应的新模块。"""

    prefix = __name__ + "."

    @classmethod
    def find_spec(cls, fullname, path=None, target=None):
        if not fullname.startswith(cls.prefix) or fullname == cls.prefix + "__main__":
            return None
        spec = find_spec("notetofilm_cli." + fullname[len(cls.prefix):])
        if spec is None:
            return None
        return spec_from_loader(fullname, cls(spec), origin=spec.origin,
                                is_package=spec.submodule_search_locations is not None)

    def __init__(self, spec):
        self.spec = spec

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        # 新旧导入共享同一个模块，避免 NTFError、Project 等类型出现两份。
        sys.modules[module.__name__] = import_module(self.spec.name)

    def get_code(self, fullname):
        # 兼容 python -m notetofilm_local.synth 等旧脚本。
        return self.spec.loader.get_code(self.spec.name)


sys.meta_path.insert(0, _LegacyImports)

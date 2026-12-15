from setuptools import setup
from setuptools.command.build_py import build_py

EXCLUDED_MODULES = {
    "qiju.backends",
    "qiju.collaborate",
    "qiju.encryption",
    "qiju.schedule",
    "qiju.sync",
}


class PersonalBuildPy(build_py):
    def find_package_modules(self, package, package_dir):
        return [
            module
            for module in super().find_package_modules(package, package_dir)
            if f"{package}.{module[1]}" not in EXCLUDED_MODULES
        ]


setup(cmdclass={"build_py": PersonalBuildPy})

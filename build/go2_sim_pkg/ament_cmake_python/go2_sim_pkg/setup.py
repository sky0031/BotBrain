from setuptools import find_packages
from setuptools import setup

setup(
    name='go2_sim_pkg',
    version='0.0.1',
    packages=find_packages(
        include=('go2_sim_pkg', 'go2_sim_pkg.*')),
)

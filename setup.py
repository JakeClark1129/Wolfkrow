from setuptools import setup, find_packages

packages = find_packages(where="src", include=["wolfkrow", "wolfkrow.*"])

setup(
    name='wolfkrow',
    version='1.12.0',
    description='Wolfkrow is a Task execution engine, which allows users to easily string a series of tasks together in order to create a workflow.',
    url='https://github.com/JakeClark1129/Wolfkrow',
    author='Jacob Clark',
    author_email='jakeclark1129@gmail.com',
    license='GNU GPLv3',
    packages=packages,
    package_data={'': ['core/settings.yaml', 'builder/config_file.yaml']},
    entry_points={
        'console_scripts': [
            'wolfkrow_run_task=wolfkrow.scripts.wolfkrow_run_task:main',
            'wolfkrow_import_config=wolfkrow.scripts.wolfkrow_import_config:main',
            'wolfkrow_smoke_test=wolfkrow.scripts.wolfkrow_smoke_test:main',
            'wolfkrow_describe_tasks=wolfkrow.scripts.wolfkrow_describe_tasks:main',
        ],
    },
    package_dir={
        "": "src"
    },
    install_requires=[
        'future',
        'networkx',
        'PyYAML',
    ],
)

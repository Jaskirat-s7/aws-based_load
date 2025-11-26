from setuptools import setup, find_packages

setup(
    name='aws-loadtest-platform',
    version='1.0.0',
    description='AWS Distributed Load Testing Platform',
    author='AWS Load Testing Team',
    packages=find_packages(),
    install_requires=[
        'boto3>=1.28.0',
        'pyyaml>=6.0',
        'requests>=2.31.0',
        'websocket-client>=1.6.0',
    ],
    entry_points={
        'console_scripts': [
            'loadtest=cli:main',
        ],
    },
    python_requires='>=3.8',
    classifiers=[
        'Development Status :: 4 - Beta',
        'Intended Audience :: Developers',
        'Topic :: Software Development :: Testing',
        'Programming Language :: Python :: 3.8',
        'Programming Language :: Python :: 3.9',
        'Programming Language :: Python :: 3.10',
        'Programming Language :: Python :: 3.11',
    ],
)

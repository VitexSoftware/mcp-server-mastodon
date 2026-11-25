from setuptools import setup

setup(
    name="mcp-server-mastodon",
    version="1.1.0",
    description="A comprehensive MCP server for Mastodon integration",
    long_description=open("README.md").read(),
    long_description_content_type="text/markdown",
    author="Vítězslav Dvořák",
    author_email="info@vitexsoftware.cz",
    url="https://github.com/VitexSoftware/mcp-server-mastodon",
    packages=["mcp_server_mastodon", "mastodon_mcp_server"],
    include_package_data=True,
    install_requires=[
        "fastmcp>=4.1.4",
        "Mastodon.py>=2.0.1",
        "requests>=2.28",
        "pydantic>=2",
        "python-dotenv>=1.0.1",
        "langdetect>=1.0.9",
    ],
    entry_points={
        "console_scripts": [
            "mcp-server-mastodon=mcp_server_mastodon.__main__:main",
            "mastodon-mcp=mcp_server_mastodon.__main__:main",
        ],
    },
    classifiers=[
        "Development Status :: 4 - Beta",
        "Intended Audience :: Developers",
        "Intended Audience :: End Users/Desktop",
        "License :: OSI Approved :: MIT License",
        "Operating System :: OS Independent",
        "Programming Language :: Python :: 3",
        "Topic :: Internet",
        "Topic :: Communications",
    ],
    python_requires=">=3.10",
)

from rohit_common.app_version import read_version

# setup.py reads the first __version__ line. The running app uses the latest release tag.
__version__ = "13.0.0"
__version__ = read_version(__version__)

try:
    from rohit_common.utils.sle_posting_dt import install

    install()
except ImportError:  # frappe is not importable, e.g. while building the package
    pass

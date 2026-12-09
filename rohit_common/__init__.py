__version__ = "13.0.0"

try:
    from rohit_common.utils.sle_posting_dt import install

    install()
except ImportError:  # frappe is not importable, e.g. while building the package
    pass

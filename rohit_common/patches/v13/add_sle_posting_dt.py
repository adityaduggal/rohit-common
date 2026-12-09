from rohit_common.utils import sle_posting_dt


def execute():
    """
    Adds the indexed rc_posting_dt column to the Stock Ledger Entry. It rebuilds the table
    (about 320k rows, a minute or two), so run the migrate when nobody posts stock.
    """
    sle_posting_dt.ensure_column()

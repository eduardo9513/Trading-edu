def calculate_position_size(account_balance, risk_pct, entry, stop):

    if not entry or not stop:
        return 0

    risk_amount = account_balance * risk_pct
    risk_per_share = abs(entry - stop)

    if risk_per_share <= 0:
        return 0

    size = risk_amount / risk_per_share

    return max(1, round(size))
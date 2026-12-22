"""Single source for the Mulank report price. No dependencies, so renderers and payment code share it."""
MULANK_PRICE_PAISE = 49900          # Rs 499 (Rs 299, Rs 499, Rs 999, back to Rs 499 in Dec 2026), the only amount this product charges
MULANK_LIST_PRICE_PAISE = 99900     # Rs 999 MRP, shown struck through next to the real price; never charged
MULANK_CURRENCY = "INR"
MULANK_LIST_PRICE_CONFIRMED = True  # owner confirmed Rs 999 as the genuine regular price (Dec 2026); False hides the MRP


def list_price_confirmed() -> bool:
    """The Rs 999 MRP is shown (struck through, with the saving) because the owner confirmed it is a genuine
    regular price. Set MULANK_LIST_PRICE_CONFIRMED above to False to show only Rs 499."""
    return MULANK_LIST_PRICE_CONFIRMED


def show_list_price() -> bool:
    return list_price_confirmed() and MULANK_LIST_PRICE_PAISE > MULANK_PRICE_PAISE

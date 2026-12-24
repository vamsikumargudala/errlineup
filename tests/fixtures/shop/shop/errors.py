"""Exception classes. Their messages are set here, away from where they are raised."""


class ShopError(Exception):
    pass


class OutOfStock(ShopError):
    def __init__(self, sku, wanted, left):
        self.sku = sku
        super().__init__(f"only {left} of {sku} left, {wanted} were ordered")


class PaymentDeclined(ShopError):
    default_message = "the bank declined the card"

    def __init__(self, message=None):
        super().__init__(message or self.default_message)


class CouponExpired(ShopError):
    """The type name is the whole message, which is fine."""

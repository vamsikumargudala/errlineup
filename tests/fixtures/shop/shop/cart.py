import logging

from .errors import CouponExpired, OutOfStock

log = logging.getLogger(__name__)

MAX_LINES = 50


class Cart:
    def __init__(self, stock, coupons):
        self.stock = stock
        self.coupons = coupons
        self.lines = {}
        self.closed = False

    def add(self, sku, quantity):
        if self.closed:
            raise RuntimeError("this cart is closed, start a new one")
        if quantity < 1:
            raise ValueError("invalid input")  # twin 1
        if len(self.lines) >= MAX_LINES:
            raise ValueError(f"a cart can hold {MAX_LINES} different products, remove one first")
        if sku not in self.stock:
            raise KeyError(f"no product with sku {sku}")
        if self.stock[sku] < quantity:
            raise OutOfStock(sku, quantity, self.stock[sku])
        self.lines[sku] = quantity

    def remove(self, sku):
        if self.closed:
            raise RuntimeError("this cart is closed, start a new one")  # same check, so not a twin
        if sku not in self.lines:
            raise KeyError()  # silent

    def apply_coupon(self, code, today):
        coupon = self.coupons.get(code)
        if coupon is None:
            raise ValueError("invalid input")  # twin 1
        if coupon.expires < today:
            raise CouponExpired(code)
        if coupon.minimum > self.total():
            raise ValueError("this coupon needs a bigger order")  # withheld: coupon.minimum

    def total(self):
        try:
            return sum(self.price(sku) * n for sku, n in self.lines.items())
        except KeyError:
            log.error("something went wrong")  # twin 2
            raise

    def price(self, sku):
        raise NotImplementedError

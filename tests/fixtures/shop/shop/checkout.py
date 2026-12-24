import logging

from .errors import PaymentDeclined

logger = logging.getLogger(__name__)


def charge(gateway, card, amount, token, expected_token):
    if token != expected_token:
        raise PermissionError("request signature check failed")  # must not suggest logging the token
    if amount <= 0:
        msg = f"cannot charge {amount}, the amount must be above zero"
        raise ValueError(msg)
    try:
        receipt = gateway.charge(card, amount)
    except TimeoutError as exc:
        logger.error("payment gateway timed out after %s seconds", gateway.timeout)
        raise ConnectionError("payment gateway did not answer in time") from exc
    except OSError:
        logger.exception("gateway call failed")  # prints the traceback, so not judged
        raise
    if receipt.status == "declined":
        raise PaymentDeclined()
    if receipt.currency not in ("INR", "USD"):
        raise ValueError("unsupported currency")  # withheld: receipt.currency
    return receipt


def ship(order, courier):
    if not order.address:
        logger.error("something went wrong")  # twin 2
        return None
    for warehouse in courier.warehouses:
        if warehouse.has(order):
            return warehouse
    raise LookupError("no warehouse can ship the whole order")


def parse_quantity(text):
    try:
        value = int(text)
        if value > 999:
            raise ValueError  # caught right below, nobody sees it
    except ValueError:
        return None
    return value


def legacy_export(order):
    raise RuntimeError("invalid input")  # errlineup: ignore

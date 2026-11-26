"""Events that notify customers, the placeholders each one offers, and the starter text for every channel.

Placeholders are written {like_this}. Staff can edit the text (Admin → Notifications & offers) but only use the
placeholders listed for the event; {store} and {name} are always available.
"""
COMMON = ("name", "store")

EVENTS: dict[str, dict] = {
    "welcome": {
        "label": "Registration (welcome)", "placeholders": COMMON + ("link",),
        "in_app": ("Welcome to {store}!", "Your account is ready. Explore the shop and check out our membership plans."),
        "email": ("Welcome to {store}", "Hi {name},\n\nThanks for creating an account with {store}. You can now shop, track orders and save "
                  "your favourites.\n\nStart shopping: {link}\n\nHappy shopping,\n{store}"),
        "sms": (None, "Welcome to {store}, {name}! Your account is ready."),
        "off": ("sms",),
    },
    "membership_activated": {
        "label": "Membership purchase", "placeholders": COMMON + ("plan", "number", "ends_on", "link"),
        "in_app": ("Your {plan} membership is active", "Member prices apply to your orders until {ends_on}."),
        "email": ("Your {plan} membership is active", "Hi {name},\n\nYour {plan} membership ({number}) is active until {ends_on}. "
                  "Member prices are applied automatically at checkout.\n\nSee your membership: {link}\n\n{store}"),
        "sms": (None, "{store}: your {plan} membership is active till {ends_on}. Member prices apply automatically."),
    },
    "membership_expiring": {
        "label": "Membership expiring soon", "placeholders": COMMON + ("plan", "ends_on", "days", "link"),
        "in_app": ("Your {plan} membership ends in {days} days", "Renew before {ends_on} to keep your member prices."),
        "email": ("Your {plan} membership ends on {ends_on}", "Hi {name},\n\nYour {plan} membership ends in {days} days, on {ends_on}. "
                  "Renew now to keep your member prices without a break.\n\nRenew: {link}\n\n{store}"),
        "sms": (None, "{store}: your {plan} membership ends on {ends_on}. Renew to keep member prices: {link}"),
    },
    "membership_expired": {
        "label": "Membership expired", "placeholders": COMMON + ("plan", "link"),
        "in_app": ("Your {plan} membership has ended", "Join again any time to get member prices back."),
        "email": ("Your {plan} membership has ended", "Hi {name},\n\nYour {plan} membership has ended, so member prices no longer apply. "
                  "You can join again any time: {link}\n\n{store}"),
        "sms": (None, "{store}: your {plan} membership has ended. Rejoin: {link}"),
        "off": ("sms",),
    },
    "order_confirmed": {
        "label": "Order confirmation", "placeholders": COMMON + ("order_number", "total", "payment", "items", "link"),
        "in_app": ("Order {order_number} confirmed", "{items} item(s), {total}. We'll let you know when it ships."),
        "email": ("Your order {order_number} is confirmed", "Hi {name},\n\nThank you for your order! Order {order_number} is confirmed.\n\n"
                  "Items: {items}\nTotal: {total}\nPayment: {payment}\n\nTrack your order: {link}\n\n{store}"),
        "sms": (None, "{store}: order {order_number} confirmed, total {total}. Track: {link}"),
    },
    "payment_received": {
        "label": "Payment confirmation", "placeholders": COMMON + ("order_number", "amount", "method", "reference", "link"),
        "in_app": ("Payment received", "We received {amount} for order {order_number}."),
        "email": ("Payment received for {order_number}", "Hi {name},\n\nWe received your payment of {amount} ({method}) for order "
                  "{order_number}.\nPayment reference: {reference}\n\nView your order: {link}\n\n{store}"),
        "sms": (None, "{store}: payment of {amount} received for order {order_number}."),
        "off": ("sms",),
    },
    "order_shipped": {
        "label": "Order shipped", "placeholders": COMMON + ("order_number", "partner", "tracking", "tracking_url", "link"),
        "in_app": ("Order {order_number} has shipped", "{partner}, tracking number {tracking}."),
        "email": ("Your order {order_number} is on its way", "Hi {name},\n\nGood news — order {order_number} has shipped with {partner}.\n"
                  "Tracking number: {tracking}\nTrack the parcel: {tracking_url}\n\nYour order: {link}\n\n{store}"),
        "sms": (None, "{store}: order {order_number} shipped via {partner}, AWB {tracking}. {tracking_url}"),
    },
    "order_delivered": {
        "label": "Delivery", "placeholders": COMMON + ("order_number", "link"),
        "in_app": ("Order {order_number} delivered", "Enjoy! You can download the invoice from your order."),
        "email": ("Order {order_number} delivered", "Hi {name},\n\nOrder {order_number} has been delivered. Your invoice is on the order page: "
                  "{link}\n\nIf anything isn't right, you can request a return from the same page.\n\n{store}"),
        "sms": (None, "{store}: order {order_number} delivered. Thank you for shopping with us!"),
    },
    "order_cancelled": {
        "label": "Cancellation", "placeholders": COMMON + ("order_number", "reason", "link"),
        "in_app": ("Order {order_number} cancelled", "{reason}"),
        "email": ("Order {order_number} has been cancelled", "Hi {name},\n\nOrder {order_number} has been cancelled.\nReason: {reason}\n\n"
                  "If you paid online, the refund is on its way to your original payment method.\n\n{link}\n\n{store}"),
        "sms": (None, "{store}: order {order_number} cancelled. {reason}"),
    },
    "refund_processed": {
        "label": "Refund", "placeholders": COMMON + ("order_number", "amount", "method", "link"),
        "in_app": ("Refund of {amount} for {order_number}", "Refunded via {method}."),
        "email": ("Refund of {amount} for order {order_number}", "Hi {name},\n\nWe've refunded {amount} for order {order_number} ({method}). "
                  "Bank and card refunds can take 5–7 working days to show.\n\n{link}\n\n{store}"),
        "sms": (None, "{store}: refund of {amount} for order {order_number} processed ({method})."),
    },
}


def defaults() -> list[dict]:
    rows = []
    for event, spec in EVENTS.items():
        for channel in ("in_app", "email", "sms"):
            subject, body = spec[channel]
            rows.append({"event": event, "channel": channel, "subject": subject, "body": body,
                         "is_active": channel not in spec.get("off", ())})
    return rows

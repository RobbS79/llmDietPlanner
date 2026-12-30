"""May this user generate a plan now, and on which allowance.

One place for the rule the classic plan form and the one-sentence plan
(KAN-2325) share: the email must be verified; an active subscription within
its monthly quota pays; otherwise a lifetime free generation; otherwise 402.
"""
from dataclasses import dataclass
from typing import Optional

from billing.entitlements import active_subscription
from login_app.models import UserProfile


@dataclass
class Entitlement:
    paid: bool = False
    free: bool = False
    #: (http status, code, Czech message) when the user may not generate.
    refusal: Optional[tuple] = None
    subscription: object = None
    profile: object = None

    def use(self) -> None:
        """Count one plan. Call only once the plan is really created."""
        if self.paid:
            self.subscription.plans_used_this_period += 1
            self.subscription.save(update_fields=['plans_used_this_period', 'updated_at'])
        elif self.free:
            self.profile.use_free_generation()


def entitlement(user) -> Entitlement:
    profile, _ = UserProfile.objects.get_or_create(user=user)
    if not profile.email_verified:
        return Entitlement(profile=profile, refusal=(
            403, 'EMAIL_NOT_VERIFIED',
            "Než vygenerujete jídelníček, potvrďte prosím svou e-mailovou adresu "
            "podle odkazu v e-mailu, který jsme vám poslali."))
    subscription = active_subscription(user)
    paid = bool(subscription and subscription.within_monthly_quota())
    free = (not paid) and profile.has_free_generations()
    if not paid and not free:
        return Entitlement(profile=profile, subscription=subscription, refusal=(
            402, 'PAYMENT_REQUIRED', "Vyčerpali jste své generování. Vyberte si předplatné."))
    return Entitlement(paid=paid, free=free, subscription=subscription, profile=profile)

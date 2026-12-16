from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import Broker, BrokerInvestorAssignment, Investor, User
from ipo.models import IPO
from market.models import BrokerSecurityAssignment, Company, MarketData, Security
from notifications.models import Notification
from trading.models import Holding, Order, Trade, TradingAccount, Transaction

PASSWORD = "Test@12345"


def make_investor(username, client_id):
    user = User.objects.create_user(username, password=PASSWORD, role=User.Role.INVESTOR)
    return Investor.objects.create(user=user, client_id=client_id)


def make_broker(username, code):
    user = User.objects.create_user(username, password=PASSWORD, role=User.Role.BROKER)
    return Broker.objects.create(user=user, broker_code=code, name=f"Broker {code}")


@override_settings(TRADING_PIN_REQUIRED=False)
class BaseCase(APITestCase):
    def setUp(self):
        self.inv1 = make_investor("inv1", "INV1")
        self.inv2 = make_investor("inv2", "INV2")
        self.brk1 = make_broker("brk1", "BRK1")
        self.brk2 = make_broker("brk2", "BRK2")
        BrokerInvestorAssignment.objects.create(broker=self.brk1, investor=self.inv1)

        company = Company.objects.create(name="Co", registration_number="R1")
        self.sec = Security.objects.create(company=company, symbol="AAA", name="AAA Ltd", isin="NP0000000001")
        BrokerSecurityAssignment.objects.create(broker=self.brk1, security=self.sec)

        self.acc1 = TradingAccount.objects.create(investor=self.inv1, broker=self.brk1, account_number="A1")
        self.acc2 = TradingAccount.objects.create(investor=self.inv2, broker=self.brk1, account_number="A2")

        today = timezone.localdate()
        for i in range(1, 4):
            MarketData.objects.create(
                security=self.sec, trading_date=today - timedelta(days=i),
                open_price=100, high_price=110, low_price=95, close_price=100 + i,
                volume=1000, turnover=100000,
            )

    def login(self, username):
        response = self.client.post(
            "/api/v1/auth/login/", {"username": username, "password": PASSWORD}, format="json"
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
        return response

    def logout(self):
        self.client.credentials()

    def order_payload(self, **overrides):
        data = {
            "trading_account": self.acc1.pk,
            "security": self.sec.pk,
            "order_type": "BUY",
            "quantity": "10",
            "price": "100.00",
        }
        data.update(overrides)
        return data


class AuthTests(BaseCase):
    def test_login_returns_role_and_tokens(self):
        response = self.login("inv1")
        self.assertEqual(response.data["role"], "INVESTOR")
        self.assertIn("refresh", response.data)

    def test_me_returns_own_profile_only(self):
        self.login("inv1")
        response = self.client.get("/api/v1/auth/me/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["investor"]["client_id"], "INV1")
        self.assertIsNone(response.data["broker"])

    def test_inactive_investor_cannot_login(self):
        self.inv1.is_active = False
        self.inv1.save()
        response = self.client.post(
            "/api/v1/auth/login/", {"username": "inv1", "password": PASSWORD}, format="json"
        )
        self.assertEqual(response.status_code, 401)

    def test_logout_blacklists_refresh_token(self):
        login = self.login("inv1")
        response = self.client.post("/api/v1/auth/logout/", {"refresh": login.data["refresh"]}, format="json")
        self.assertEqual(response.status_code, 205)
        again = self.client.post("/api/v1/auth/refresh/", {"refresh": login.data["refresh"]}, format="json")
        self.assertEqual(again.status_code, 401)

    def test_anonymous_gets_401(self):
        self.assertEqual(self.client.get("/api/v1/trading/holdings/").status_code, 401)

    def test_roles_are_separated(self):
        self.login("brk1")
        self.assertEqual(self.client.get("/api/v1/trading/holdings/").status_code, 403)
        self.login("inv1")
        self.assertEqual(self.client.get("/api/v1/broker/dashboard/").status_code, 403)


class DataIntegrityTests(BaseCase):
    def test_duplicate_market_data_rejected(self):
        existing = MarketData.objects.first()
        with self.assertRaises(IntegrityError), transaction.atomic():
            MarketData.objects.create(
                security=self.sec, trading_date=existing.trading_date,
                open_price=1, high_price=2, low_price=1, close_price=1, volume=1, turnover=1,
            )

    def test_low_above_high_rejected(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            MarketData.objects.create(
                security=self.sec, trading_date=timezone.localdate(),
                open_price=10, high_price=5, low_price=9, close_price=7, volume=1, turnover=1,
            )

    def test_duplicate_holding_rejected(self):
        Holding.objects.create(investor=self.inv1, security=self.sec, quantity=1, average_cost=1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Holding.objects.create(investor=self.inv1, security=self.sec, quantity=1, average_cost=1)

    def test_duplicate_assignment_rejected(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            BrokerInvestorAssignment.objects.create(broker=self.brk1, investor=self.inv1)

    def test_profile_must_match_user_role(self):
        wrong = User.objects.create_user("wrong", password=PASSWORD, role=User.Role.BROKER)
        with self.assertRaises(DjangoValidationError):
            Investor(user=wrong, client_id="X1").full_clean()


class MarketTests(BaseCase):
    def test_securities_and_historical_label(self):
        self.login("inv1")
        self.assertEqual(self.client.get("/api/v1/market/securities/").data["count"], 1)
        response = self.client.get(f"/api/v1/market/securities/{self.sec.pk}/market-data/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["data_type"], "historical")
        self.assertEqual(response.data["count"], 3)

    def test_inactive_security_hidden(self):
        self.sec.is_active = False
        self.sec.save()
        self.login("inv1")
        self.assertEqual(self.client.get("/api/v1/market/securities/").data["count"], 0)
        self.assertEqual(self.client.get(f"/api/v1/market/securities/{self.sec.pk}/").status_code, 404)

    def test_date_filter(self):
        self.login("inv1")
        cutoff = (timezone.localdate() - timedelta(days=1)).isoformat()
        response = self.client.get(f"/api/v1/market/securities/{self.sec.pk}/market-data/?to_date={cutoff}")
        self.assertEqual(response.data["count"], 3)
        response = self.client.get(
            f"/api/v1/market/securities/{self.sec.pk}/market-data/?from_date={timezone.localdate().isoformat()}"
        )
        self.assertEqual(response.data["count"], 0)


class InvestorOrderTests(BaseCase):
    def test_place_buy_order(self):
        self.login("inv1")
        response = self.client.post("/api/v1/trading/orders/", self.order_payload(), format="json")
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.data["status"], "PENDING")
        self.assertEqual(response.data["estimated_value"], "1000.00")
        self.assertTrue(Notification.objects.filter(investor=self.inv1, notification_type="ORDER").exists())

    def test_invalid_orders_rejected(self):
        self.login("inv1")
        for bad in (
            {"quantity": "0"}, {"quantity": "-5"}, {"price": "0"},
            {"order_type": "HOLD"}, {"security": 9999},
        ):
            response = self.client.post("/api/v1/trading/orders/", self.order_payload(**bad), format="json")
            self.assertEqual(response.status_code, 400, bad)

    def test_cannot_use_someone_elses_account(self):
        self.login("inv1")
        response = self.client.post(
            "/api/v1/trading/orders/", self.order_payload(trading_account=self.acc2.pk), format="json"
        )
        self.assertEqual(response.status_code, 400)

    def test_inactive_account_rejected(self):
        self.acc1.is_active = False
        self.acc1.save()
        self.login("inv1")
        response = self.client.post("/api/v1/trading/orders/", self.order_payload(), format="json")
        self.assertEqual(response.status_code, 400)

    def test_sell_more_than_held_rejected(self):
        Holding.objects.create(investor=self.inv1, security=self.sec, quantity=5, average_cost=90)
        self.login("inv1")
        response = self.client.post(
            "/api/v1/trading/orders/", self.order_payload(order_type="SELL", quantity="6"), format="json"
        )
        self.assertEqual(response.status_code, 422)
        ok = self.client.post(
            "/api/v1/trading/orders/", self.order_payload(order_type="SELL", quantity="5"), format="json"
        )
        self.assertEqual(ok.status_code, 201)

    def test_open_sells_reserve_holding(self):
        Holding.objects.create(investor=self.inv1, security=self.sec, quantity=10, average_cost=90)
        self.login("inv1")
        first = self.client.post(
            "/api/v1/trading/orders/", self.order_payload(order_type="SELL", quantity="7"), format="json"
        )
        self.assertEqual(first.status_code, 201)
        second = self.client.post(
            "/api/v1/trading/orders/", self.order_payload(order_type="SELL", quantity="4"), format="json"
        )
        self.assertEqual(second.status_code, 422)

    def test_preview_does_not_save(self):
        self.login("inv1")
        response = self.client.post("/api/v1/trading/orders/preview/", self.order_payload(), format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["estimated_value"], "1000.00")
        self.assertEqual(Order.objects.count(), 0)

    def test_cancel_rules(self):
        self.login("inv1")
        created = self.client.post("/api/v1/trading/orders/", self.order_payload(), format="json")
        order_id = created.data["id"]
        cancelled = self.client.post(f"/api/v1/trading/orders/{order_id}/cancel/")
        self.assertEqual(cancelled.status_code, 200)
        self.assertEqual(cancelled.data["status"], "CANCELLED")
        again = self.client.post(f"/api/v1/trading/orders/{order_id}/cancel/")
        self.assertEqual(again.status_code, 400)

    def test_investor_cannot_see_other_investors_orders(self):
        self.login("inv1")
        created = self.client.post("/api/v1/trading/orders/", self.order_payload(), format="json")
        order_id = created.data["id"]
        self.login("inv2")
        self.assertEqual(self.client.get("/api/v1/trading/orders/").data["count"], 0)
        self.assertEqual(self.client.get(f"/api/v1/trading/orders/{order_id}/").status_code, 404)
        self.assertEqual(self.client.post(f"/api/v1/trading/orders/{order_id}/cancel/").status_code, 404)


class BrokerLifecycleTests(BaseCase):
    def place_and_submit(self, **overrides):
        self.login("inv1")
        created = self.client.post("/api/v1/trading/orders/", self.order_payload(**overrides), format="json")
        self.assertEqual(created.status_code, 201, created.content)
        order_id = created.data["id"]
        self.login("brk1")
        submitted = self.client.post(f"/api/v1/broker/orders/{order_id}/submit/")
        self.assertEqual(submitted.status_code, 200, submitted.content)
        return order_id

    def test_full_buy_lifecycle(self):
        order_id = self.place_and_submit()
        done = self.client.post(f"/api/v1/broker/orders/{order_id}/execute/", {}, format="json")
        self.assertEqual(done.status_code, 200, done.content)
        self.assertEqual(done.data["status"], "EXECUTED")
        self.assertEqual(Decimal(done.data["executed_quantity"]), Decimal("10"))

        trade = Trade.objects.get(order_id=order_id)
        self.assertEqual(trade.quantity, Decimal("10"))
        self.assertEqual(trade.transaction.amount, Decimal("1000.00"))
        self.assertEqual(trade.transaction.transaction_type, "BUY")

        holding = Holding.objects.get(investor=self.inv1, security=self.sec)
        self.assertEqual(holding.quantity, Decimal("10"))
        self.assertEqual(holding.average_cost, Decimal("100"))
        self.assertTrue(Notification.objects.filter(investor=self.inv1, notification_type="TRADE").exists())

    def test_partial_fills_and_weighted_average_cost(self):
        order_id = self.place_and_submit(quantity="10", price="100.00")
        first = self.client.post(
            f"/api/v1/broker/orders/{order_id}/execute/",
            {"quantity": "4", "execution_price": "90.00"}, format="json",
        )
        self.assertEqual(first.data["status"], "PARTIALLY_EXECUTED")
        second = self.client.post(
            f"/api/v1/broker/orders/{order_id}/execute/",
            {"quantity": "6", "execution_price": "100.00"}, format="json",
        )
        self.assertEqual(second.data["status"], "EXECUTED")
        self.assertEqual(Trade.objects.filter(order_id=order_id).count(), 2)
        holding = Holding.objects.get(investor=self.inv1, security=self.sec)
        self.assertEqual(holding.quantity, Decimal("10"))
        # (4*90 + 6*100) / 10 = 96
        self.assertEqual(holding.average_cost, Decimal("96"))

    def test_cannot_overfill(self):
        order_id = self.place_and_submit(quantity="10")
        response = self.client.post(
            f"/api/v1/broker/orders/{order_id}/execute/", {"quantity": "11"}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Trade.objects.count(), 0)

    def test_limit_price_rules(self):
        order_id = self.place_and_submit(order_type="BUY", price="100.00")
        response = self.client.post(
            f"/api/v1/broker/orders/{order_id}/execute/", {"execution_price": "101.00"}, format="json"
        )
        self.assertEqual(response.status_code, 400)

    def test_sell_updates_holding_and_clears_it(self):
        Holding.objects.create(investor=self.inv1, security=self.sec, quantity=10, average_cost=80)
        order_id = self.place_and_submit(order_type="SELL", quantity="10", price="100.00")
        done = self.client.post(
            f"/api/v1/broker/orders/{order_id}/execute/", {"execution_price": "105.00"}, format="json"
        )
        self.assertEqual(done.status_code, 200, done.content)
        holding = Holding.objects.get(investor=self.inv1, security=self.sec)
        self.assertEqual(holding.quantity, Decimal("0"))
        self.assertEqual(holding.average_cost, Decimal("0"))
        self.assertEqual(Transaction.objects.get(trade__order_id=order_id).transaction_type, "SELL")
        self.login("inv1")
        self.assertEqual(self.client.get("/api/v1/trading/holdings/").data["count"], 0)

    def test_execute_requires_submission(self):
        self.login("inv1")
        created = self.client.post("/api/v1/trading/orders/", self.order_payload(), format="json")
        self.login("brk1")
        response = self.client.post(f"/api/v1/broker/orders/{created.data['id']}/execute/", {}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_reject_flow(self):
        self.login("inv1")
        created = self.client.post("/api/v1/trading/orders/", self.order_payload(), format="json")
        self.login("brk1")
        response = self.client.post(
            f"/api/v1/broker/orders/{created.data['id']}/reject/", {"reason": "Price out of range"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "REJECTED")
        again = self.client.post(f"/api/v1/broker/orders/{created.data['id']}/submit/")
        self.assertEqual(again.status_code, 400)

    def test_broker_cannot_touch_unassigned_investor(self):
        # inv2 has no active assignment to brk1, so acc2 is outside brk1's scope.
        order = Order.objects.create(
            trading_account=self.acc2, security=self.sec, order_type="BUY", quantity=1, price=100
        )
        self.login("brk1")
        self.assertEqual(self.client.post(f"/api/v1/broker/orders/{order.pk}/submit/").status_code, 404)
        self.assertEqual(self.client.get("/api/v1/broker/orders/").data["count"], 0)
        self.assertEqual(self.client.get(f"/api/v1/broker/investors/{self.inv2.pk}/").status_code, 404)

    def test_other_broker_sees_nothing(self):
        self.place_and_submit()
        self.login("brk2")
        self.assertEqual(self.client.get("/api/v1/broker/orders/").data["count"], 0)
        self.assertEqual(self.client.get("/api/v1/broker/investors/").data["count"], 0)

    def test_broker_needs_security_assignment(self):
        self.login("inv1")
        created = self.client.post("/api/v1/trading/orders/", self.order_payload(), format="json")
        BrokerSecurityAssignment.objects.filter(broker=self.brk1).update(is_active=False)
        self.login("brk1")
        response = self.client.post(f"/api/v1/broker/orders/{created.data['id']}/submit/")
        self.assertEqual(response.status_code, 403)

    def test_inactive_assignment_removes_access(self):
        BrokerInvestorAssignment.objects.filter(broker=self.brk1, investor=self.inv1).update(is_active=False)
        self.login("brk1")
        self.assertEqual(self.client.get("/api/v1/broker/investors/").data["count"], 0)

    def test_broker_views_investor_portfolio_and_dashboard(self):
        order_id = self.place_and_submit()
        self.client.post(f"/api/v1/broker/orders/{order_id}/execute/", {}, format="json")
        portfolio = self.client.get(f"/api/v1/broker/investors/{self.inv1.pk}/portfolio/")
        self.assertEqual(portfolio.status_code, 200)
        self.assertEqual(portfolio.data["summary"]["holding_count"], 1)
        dashboard = self.client.get("/api/v1/broker/dashboard/")
        self.assertEqual(dashboard.data["investors"], 1)
        self.assertEqual(dashboard.data["trades_today"], 1)
        self.assertEqual(self.client.get("/api/v1/broker/trades/").data["count"], 1)
        self.assertEqual(self.client.get("/api/v1/broker/transactions/").data["count"], 1)

    def test_investor_sees_own_trades_and_transactions(self):
        order_id = self.place_and_submit()
        self.client.post(f"/api/v1/broker/orders/{order_id}/execute/", {}, format="json")
        self.login("inv1")
        self.assertEqual(self.client.get("/api/v1/trading/trades/").data["count"], 1)
        self.assertEqual(self.client.get("/api/v1/trading/transactions/").data["count"], 1)
        portfolio = self.client.get("/api/v1/trading/portfolio/")
        self.assertEqual(portfolio.data["summary"]["total_invested"], "1000.00")
        self.login("inv2")
        self.assertEqual(self.client.get("/api/v1/trading/trades/").data["count"], 0)


class IPOTests(BaseCase):
    def make_ipo(self, **overrides):
        today = timezone.localdate()
        data = dict(
            security=self.sec, issue_name="IPO One", issue_price=100, total_units=10000,
            minimum_units=10, maximum_units=100,
            opening_date=today - timedelta(days=1), closing_date=today + timedelta(days=3),
            status=IPO.Status.OPEN,
        )
        data.update(overrides)
        return IPO.objects.create(**data)

    def test_apply_flow(self):
        ipo = self.make_ipo()
        self.login("inv1")
        listing = self.client.get("/api/v1/ipo/")
        self.assertTrue(listing.data["results"][0]["open_for_applications"])
        response = self.client.post("/api/v1/ipo/applications/", {"ipo": ipo.pk, "requested_units": 20}, format="json")
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.data["amount_payable"], "2000.00")
        duplicate = self.client.post("/api/v1/ipo/applications/", {"ipo": ipo.pk, "requested_units": 20}, format="json")
        self.assertEqual(duplicate.status_code, 400)
        self.assertEqual(self.client.get("/api/v1/ipo/applications/").data["count"], 1)

    def test_unit_limits(self):
        ipo = self.make_ipo()
        self.login("inv1")
        for units in (5, 101):
            response = self.client.post("/api/v1/ipo/applications/", {"ipo": ipo.pk, "requested_units": units}, format="json")
            self.assertEqual(response.status_code, 400, units)

    def test_closed_or_upcoming_not_open(self):
        today = timezone.localdate()
        closed = self.make_ipo(issue_name="Closed", status=IPO.Status.CLOSED)
        expired = self.make_ipo(
            issue_name="Expired", opening_date=today - timedelta(days=10), closing_date=today - timedelta(days=2)
        )
        self.login("inv1")
        for ipo in (closed, expired):
            response = self.client.post("/api/v1/ipo/applications/", {"ipo": ipo.pk, "requested_units": 20}, format="json")
            self.assertEqual(response.status_code, 400, ipo.issue_name)

    def test_applications_are_private(self):
        ipo = self.make_ipo()
        self.login("inv1")
        self.client.post("/api/v1/ipo/applications/", {"ipo": ipo.pk, "requested_units": 20}, format="json")
        self.login("inv2")
        self.assertEqual(self.client.get("/api/v1/ipo/applications/").data["count"], 0)

    def test_allotment_cannot_exceed_request(self):
        ipo = self.make_ipo()
        with self.assertRaises(IntegrityError), transaction.atomic():
            from ipo.models import IPOApplication
            IPOApplication.objects.create(investor=self.inv1, ipo=ipo, requested_units=10, allotted_units=11)


class NotificationTests(BaseCase):
    def test_privacy_and_read_state(self):
        mine = Notification.objects.create(investor=self.inv1, title="Mine", message="m")
        theirs = Notification.objects.create(investor=self.inv2, title="Theirs", message="t")
        self.login("inv1")
        listing = self.client.get("/api/v1/notifications/")
        self.assertEqual(listing.data["count"], 1)
        self.assertEqual(self.client.get("/api/v1/notifications/unread-count/").data["unread"], 1)
        self.assertEqual(self.client.post(f"/api/v1/notifications/{theirs.pk}/read/").status_code, 404)
        read = self.client.post(f"/api/v1/notifications/{mine.pk}/read/")
        self.assertTrue(read.data["is_read"])
        self.assertEqual(self.client.get("/api/v1/notifications/unread-count/").data["unread"], 0)

    def test_mark_all_read(self):
        Notification.objects.create(investor=self.inv1, title="a", message="a")
        Notification.objects.create(investor=self.inv1, title="b", message="b")
        self.login("inv1")
        self.assertEqual(self.client.post("/api/v1/notifications/read-all/").data["marked_read"], 2)


class SeedCommandTests(APITestCase):
    def test_seed_runs_twice(self):
        from django.core.management import call_command
        call_command("seed_demo", verbosity=0)
        call_command("seed_demo", verbosity=0)
        self.assertEqual(Investor.objects.filter(client_id="INV001").count(), 1)


class Sprint1Tests(BaseCase):
    def test_order_by_business_keys(self):
        self.login("inv1")
        payload = {"account_number": "A1", "symbol": "aaa", "order_type": "BUY",
                   "quantity": "10", "price": "100.00"}
        response = self.client.post("/api/v1/trading/orders/", payload, format="json")
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.data["symbol"], "AAA")

    def test_business_key_of_other_investors_account_rejected(self):
        self.login("inv1")
        payload = {"account_number": "A2", "symbol": "AAA", "order_type": "BUY",
                   "quantity": "1", "price": "100.00"}
        response = self.client.post("/api/v1/trading/orders/", payload, format="json")
        self.assertEqual(response.status_code, 400)

    def test_missing_account_reference_rejected(self):
        self.login("inv1")
        payload = {"symbol": "AAA", "order_type": "BUY", "quantity": "1", "price": "100.00"}
        self.assertEqual(self.client.post("/api/v1/trading/orders/", payload, format="json").status_code, 400)

    def test_request_id_prevents_duplicates(self):
        self.login("inv1")
        payload = self.order_payload(request_id="req-1")
        first = self.client.post("/api/v1/trading/orders/", payload, format="json")
        second = self.client.post("/api/v1/trading/orders/", payload, format="json")
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(first.data["id"], second.data["id"])
        self.assertEqual(Order.objects.count(), 1)

    def test_inactive_broker_can_login_but_only_see_profile(self):
        self.brk1.is_active = False
        self.brk1.save()
        self.login("brk1")
        profile = self.client.get("/api/v1/broker/profile/")
        self.assertEqual(profile.status_code, 200)
        self.assertFalse(profile.data["is_active"])
        self.assertEqual(self.client.get("/api/v1/broker/orders/").status_code, 403)
        self.assertEqual(self.client.get("/api/v1/broker/dashboard/").status_code, 403)

    def test_broker_finds_investor_by_client_id(self):
        self.login("brk1")
        self.assertEqual(self.client.get("/api/v1/broker/investors/INV1/").status_code, 200)
        self.assertEqual(self.client.get("/api/v1/broker/investors/INV1/portfolio/").status_code, 200)
        self.assertEqual(self.client.get("/api/v1/broker/investors/INV2/").status_code, 404)


class Sprint2Tests(BaseCase):
    """Trade-desk rules. Last close in the fixture is 101 (band 90.90 to 111.10)."""

    def post(self, **overrides):
        return self.client.post("/api/v1/trading/orders/", self.order_payload(**overrides), format="json")

    def assert_refused(self, response, code):
        self.assertEqual(response.status_code, 422, response.content)
        self.assertEqual(response.data["code"], code)
        order = Order.objects.get(pk=response.data["order_id"])
        self.assertEqual(order.status, "REJECTED")
        self.assertTrue(order.rejection_reason)

    def test_fractional_quantity_refused_and_recorded(self):
        self.login("inv1")
        self.assert_refused(self.post(quantity="1.5"), "fractional_quantity")

    def test_quantity_limit(self):
        self.login("inv1")
        self.assert_refused(self.post(quantity="10001", price="100.00"), "quantity_too_large")
        self.assertEqual(self.post(quantity="10000", price="100.00").status_code, 201)

    def test_value_limit(self):
        self.login("inv1")
        from unittest import mock
        with mock.patch("trading.limits.MAX_ORDER_VALUE", Decimal("500")):
            self.assert_refused(self.post(quantity="10", price="100.00"), "value_too_large")

    def test_price_band(self):
        self.login("inv1")
        self.assert_refused(self.post(price="150.00"), "price_out_of_band")
        self.assert_refused(self.post(price="50.00"), "price_out_of_band")
        self.assertEqual(self.post(price="111.00").status_code, 201)

    def test_gate_failures_are_not_recorded(self):
        self.login("inv1")
        response = self.post(trading_account=self.acc2.pk)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Order.objects.count(), 0)

    def test_rate_limit(self):
        self.login("inv1")
        for _ in range(5):
            self.assertEqual(self.post(quantity="1").status_code, 201)
        response = self.post(quantity="1")
        self.assertEqual(response.status_code, 429)
        self.assertEqual(Order.objects.count(), 5)

    def test_open_order_limit(self):
        self.login("inv1")
        for _ in range(20):
            Order.objects.create(
                trading_account=self.acc1, security=self.sec, order_type="BUY",
                quantity=1, price=100,
            )
        Order.objects.update(created_at=timezone.now() - timedelta(hours=1))
        self.assert_refused(self.post(quantity="1"), "too_many_open_orders")

    def test_broker_must_cover_security(self):
        BrokerSecurityAssignment.objects.filter(broker=self.brk1, security=self.sec).update(is_active=False)
        self.login("inv1")
        response = self.post()
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Order.objects.count(), 0)

    def test_insufficient_holding_is_recorded_as_rejected(self):
        self.login("inv1")
        self.assert_refused(self.post(order_type="SELL", quantity="5"), "insufficient_holding")

    def test_preview_refuses_without_recording(self):
        self.login("inv1")
        response = self.client.post(
            "/api/v1/trading/orders/preview/", self.order_payload(price="150.00"), format="json"
        )
        self.assertEqual(response.status_code, 422)
        self.assertEqual(Order.objects.count(), 0)

    def test_broker_rejection_reason_is_stored(self):
        self.login("inv1")
        order_id = self.post().data["id"]
        self.login("brk1")
        self.client.post(f"/api/v1/broker/orders/{order_id}/reject/", {"reason": "No margin"}, format="json")
        self.assertEqual(Order.objects.get(pk=order_id).rejection_reason, "No margin")


@override_settings(TRADING_PIN_REQUIRED=True)
class Sprint3PinTests(BaseCase):
    def setUp(self):
        super().setUp()
        self.login("inv1")
        self.set_pin("1234")

    def set_pin(self, pin, password=PASSWORD):
        return self.client.post("/api/v1/auth/pin/", {"password": password, "new_pin": pin}, format="json")

    def authorize(self, pin="1234", **overrides):
        data = self.order_payload(pin=pin, **overrides)
        return self.client.post("/api/v1/trading/orders/authorize/", data, format="json")

    def test_pin_is_hashed_and_me_reports_pin_set(self):
        self.inv1.refresh_from_db()
        self.assertNotEqual(self.inv1.pin_hash, "1234")
        self.assertTrue(self.inv1.pin_hash)
        self.assertTrue(self.client.get("/api/v1/auth/me/").data["investor"]["pin_set"])

    def test_set_pin_needs_password_and_valid_format(self):
        self.assertEqual(self.set_pin("5678", password="wrong").status_code, 400)
        self.assertEqual(self.set_pin("12").status_code, 400)
        self.assertEqual(self.set_pin("abcd").status_code, 400)
        self.assertEqual(self.set_pin("5678").status_code, 200)

    def test_order_without_authorization_refused(self):
        response = self.client.post("/api/v1/trading/orders/", self.order_payload(), format="json")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.data["code"], "authorization_required")
        self.assertEqual(Order.objects.count(), 0)

    def test_authorize_then_place_order(self):
        auth = self.authorize()
        self.assertEqual(auth.status_code, 200, auth.content)
        response = self.client.post(
            "/api/v1/trading/orders/",
            self.order_payload(authorization_token=auth.data["authorization_token"]), format="json",
        )
        self.assertEqual(response.status_code, 201, response.content)

    def test_token_is_single_use(self):
        token = self.authorize().data["authorization_token"]
        payload = self.order_payload(authorization_token=token)
        self.assertEqual(self.client.post("/api/v1/trading/orders/", payload, format="json").status_code, 201)
        again = self.client.post("/api/v1/trading/orders/", payload, format="json")
        self.assertEqual(again.status_code, 403)
        self.assertEqual(again.data["code"], "authorization_used")

    def test_token_bound_to_order_details(self):
        token = self.authorize(quantity="5").data["authorization_token"]
        response = self.client.post(
            "/api/v1/trading/orders/",
            self.order_payload(quantity="6", authorization_token=token), format="json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.data["code"], "authorization_mismatch")

    def test_expired_token_refused(self):
        from accounts.models import PinApproval
        token = self.authorize().data["authorization_token"]
        PinApproval.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        response = self.client.post(
            "/api/v1/trading/orders/", self.order_payload(authorization_token=token), format="json"
        )
        self.assertEqual(response.data["code"], "authorization_expired")

    def test_other_investors_token_refused(self):
        token = self.authorize().data["authorization_token"]
        self.login("inv2")
        response = self.client.post(
            "/api/v1/trading/orders/",
            self.order_payload(trading_account=self.acc2.pk, authorization_token=token), format="json",
        )
        self.assertEqual(response.status_code, 403)

    def test_wrong_pin_counts_down_then_locks(self):
        first = self.authorize(pin="0000")
        self.assertEqual(first.status_code, 400)
        self.assertEqual(int(first.data["attempts_remaining"]), 2)
        self.assertEqual(int(self.authorize(pin="0000").data["attempts_remaining"]), 1)
        locked = self.authorize(pin="0000")
        self.assertEqual(locked.status_code, 423)
        self.assertEqual(locked.data["code"], "pin_locked")
        # Even the right PIN is refused while locked.
        self.assertEqual(self.authorize().status_code, 423)

    def test_lock_expires_and_right_pin_resets_counter(self):
        for _ in range(3):
            self.authorize(pin="0000")
        Investor.objects.update(pin_locked_until=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.authorize().status_code, 200)
        self.assertEqual(int(self.authorize(pin="0000").data["attempts_remaining"]), 2)

    def test_no_pin_set_refused(self):
        Investor.objects.update(pin_hash="")
        response = self.authorize()
        self.assertEqual(response.data["code"], "pin_not_set")

    def test_retry_with_request_id_needs_no_new_token(self):
        token = self.authorize(request_id="r1").data["authorization_token"]
        payload = self.order_payload(request_id="r1", authorization_token=token)
        first = self.client.post("/api/v1/trading/orders/", payload, format="json")
        retry = self.client.post("/api/v1/trading/orders/", payload, format="json")
        self.assertEqual((first.status_code, retry.status_code), (201, 200))
        self.assertEqual(first.data["id"], retry.data["id"])

    def test_admin_action_clears_pin(self):
        from accounts.admin import InvestorAdmin
        from django.contrib.admin.sites import site
        from unittest import mock
        admin_obj = InvestorAdmin(Investor, site)
        with mock.patch.object(admin_obj, "message_user"):
            admin_obj.clear_pin(None, Investor.objects.filter(pk=self.inv1.pk))
        self.inv1.refresh_from_db()
        self.assertFalse(self.inv1.pin_set)


class Sprint4BrokerTests(BaseCase):
    def place(self, **o):
        self.login("inv1")
        order_id = self.client.post("/api/v1/trading/orders/", self.order_payload(**o), format="json").data["id"]
        self.login("brk1")
        return order_id

    def test_activity_log_records_each_action(self):
        oid = self.place()
        self.client.post(f"/api/v1/broker/orders/{oid}/submit/")
        self.client.post(f"/api/v1/broker/orders/{oid}/execute/", {}, format="json")
        rows = self.client.get("/api/v1/broker/activity/").data["results"]
        self.assertEqual([r["action"] for r in rows], ["EXECUTED", "SUBMITTED"])
        self.assertEqual(rows[0]["client_id"], "INV1")

    def test_reject_is_logged_with_reason(self):
        oid = self.place()
        self.client.post(f"/api/v1/broker/orders/{oid}/reject/", {"reason": "Bad price"}, format="json")
        row = self.client.get("/api/v1/broker/activity/").data["results"][0]
        self.assertEqual(row["action"], "REJECTED")
        self.assertIn("Bad price", row["details"])

    def test_activity_is_per_broker(self):
        oid = self.place()
        self.client.post(f"/api/v1/broker/orders/{oid}/submit/")
        self.login("brk2")
        self.assertEqual(self.client.get("/api/v1/broker/activity/").data["count"], 0)

    def test_broker_notifications(self):
        self.place()
        items = self.client.get("/api/v1/broker/notifications/").data
        self.assertEqual(items[0]["kind"], "ORDER")
        self.assertIn("INV1", items[0]["message"])

    def test_broker_market_data_limited_to_authorised(self):
        self.login("brk1")
        ok = self.client.get(f"/api/v1/broker/securities/{self.sec.pk}/market-data/")
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.data["count"], 3)
        self.login("brk2")
        self.assertEqual(self.client.get(f"/api/v1/broker/securities/{self.sec.pk}/market-data/").status_code, 404)

    def test_trades_show_client_id(self):
        oid = self.place()
        self.client.post(f"/api/v1/broker/orders/{oid}/submit/")
        self.client.post(f"/api/v1/broker/orders/{oid}/execute/", {}, format="json")
        self.assertEqual(self.client.get("/api/v1/broker/trades/").data["results"][0]["client_id"], "INV1")
        self.assertEqual(self.client.get("/api/v1/broker/transactions/").data["results"][0]["client_id"], "INV1")


class Sprint5IPOAllotmentTests(BaseCase):
    def setUp(self):
        super().setUp()
        from ipo.models import IPOApplication
        self.IPOApplication = IPOApplication
        self.ipo = IPO.objects.create(
            security=self.sec, issue_name="Allot IPO", issue_price=100, total_units=100,
            minimum_units=10, maximum_units=100,
            opening_date=timezone.localdate() - timedelta(days=1),
            closing_date=timezone.localdate() + timedelta(days=1), status=IPO.Status.OPEN,
        )
        self.inv3 = make_investor("inv3", "INV3")

    def apply(self, investor, units):
        return self.IPOApplication.objects.create(investor=investor, ipo=self.ipo, requested_units=units)

    def test_cannot_allot_an_open_ipo(self):
        from ipo import services
        with self.assertRaises(services.IPOError):
            services.allot_ipo(self.ipo.pk)

    def test_close_then_applications_refused(self):
        from ipo import services
        services.close_ipo(self.ipo.pk)
        self.login("inv1")
        response = self.client.post("/api/v1/ipo/applications/", {"ipo": self.ipo.pk, "requested_units": 10}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_close_only_open(self):
        from ipo import services
        services.close_ipo(self.ipo.pk)
        with self.assertRaises(services.IPOError):
            services.close_ipo(self.ipo.pk)

    def test_first_come_first_served_with_partial_and_none(self):
        from ipo import services
        a = self.apply(self.inv1, 60)
        b = self.apply(self.inv2, 60)
        c = self.apply(self.inv3, 10)
        services.close_ipo(self.ipo.pk)
        self.assertEqual(services.allot_ipo(self.ipo.pk), (1, 1, 1))
        for app in (a, b, c):
            app.refresh_from_db()
        self.assertEqual((a.status, a.allotted_units), ("ALLOTTED", 60))
        self.assertEqual((b.status, b.allotted_units), ("PARTIALLY_ALLOTTED", 40))
        self.assertEqual((c.status, c.allotted_units), ("NOT_ALLOTTED", 0))
        self.assertIsNotNone(a.processed_at)
        self.ipo.refresh_from_db()
        self.assertEqual(self.ipo.status, "COMPLETED")

    def test_total_allotted_never_exceeds_supply(self):
        from ipo import services
        for inv in (self.inv1, self.inv2, self.inv3):
            self.apply(inv, 50)
        services.close_ipo(self.ipo.pk)
        services.allot_ipo(self.ipo.pk)
        total = sum(self.IPOApplication.objects.values_list("allotted_units", flat=True))
        self.assertEqual(total, 100)

    def test_allotment_runs_only_once(self):
        from ipo import services
        self.apply(self.inv1, 10)
        services.close_ipo(self.ipo.pk)
        services.allot_ipo(self.ipo.pk)
        with self.assertRaises(services.IPOError):
            services.allot_ipo(self.ipo.pk)

    def test_investor_notified_and_sees_result(self):
        from ipo import services
        self.apply(self.inv1, 30)
        services.close_ipo(self.ipo.pk)
        services.allot_ipo(self.ipo.pk)
        self.login("inv1")
        notes = self.client.get("/api/v1/notifications/").data["results"]
        self.assertTrue(any("allotted 30 units" in n["message"] for n in notes))
        app = self.client.get("/api/v1/ipo/applications/").data["results"][0]
        self.assertEqual((app["status"], app["allotted_units"]), ("ALLOTTED", 30))

    def test_admin_actions_report_errors(self):
        from django.contrib.admin.sites import site
        from ipo.admin import IPOAdmin
        from unittest import mock
        admin_obj = IPOAdmin(IPO, site)
        with mock.patch.object(admin_obj, "message_user") as msg:
            admin_obj.allot_units(None, IPO.objects.filter(pk=self.ipo.pk))  # still OPEN
            self.assertIn("close the IPO", msg.call_args[0][1])
            admin_obj.close_applications(None, IPO.objects.filter(pk=self.ipo.pk))
        self.ipo.refresh_from_db()
        self.assertEqual(self.ipo.status, "CLOSED")


class Sprint6ImportTests(BaseCase):
    HEADER = "symbol,date,open,high,low,close,volume,turnover\n"

    def run_csv(self, body, **kw):
        import os, tempfile
        from market.scraper.pipeline import run_import
        from market.scraper.sources import CsvFileSource
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8") as handle:
            handle.write(body)
        try:
            return run_import(CsvFileSource(handle.name), **kw)
        finally:
            os.unlink(handle.name)

    def test_inserts_new_rows_and_logs_run(self):
        from market.models import ImportRun
        report = self.run_csv(self.HEADER + "AAA,2026-01-05,100,110,95,105,1000,105000\n")
        self.assertEqual((report.status, report.inserted), ("SUCCESS", 1))
        data = MarketData.objects.get(security=self.sec, trading_date="2026-01-05")
        self.assertEqual(data.close_price, Decimal("105.00"))
        self.assertEqual(ImportRun.objects.get().status, "SUCCESS")

    def test_rerun_is_idempotent_and_changed_rows_update(self):
        row = "AAA,2026-01-05,100,110,95,105,1000,105000\n"
        self.run_csv(self.HEADER + row)
        again = self.run_csv(self.HEADER + row)
        self.assertEqual((again.inserted, again.updated, again.unchanged), (0, 0, 1))
        changed = self.run_csv(self.HEADER + "AAA,2026-01-05,100,110,95,106,1000,106000\n")
        self.assertEqual(changed.updated, 1)
        self.assertEqual(MarketData.objects.filter(security=self.sec, trading_date="2026-01-05").count(), 1)

    def test_bad_rows_skipped_good_rows_saved(self):
        body = self.HEADER + (
            "AAA,2026-01-05,100,110,95,105,1000,105000\n"
            "AAA,2026-01-06,100,90,95,105,1000,105000\n"   # low above high
            "AAA,2026-01-07,100,110,95,105,1000,105000\n"
            "AAA,2026-01-08,100,110,95,105,1000,105000\n"
        )
        report = self.run_csv(body)
        self.assertEqual((report.status, report.inserted, report.skipped), ("PARTIAL", 3, 1))
        self.assertIn("row 3", report.errors[0])

    def test_unknown_symbol_is_never_created(self):
        body = self.HEADER + (
            "AAA,2026-01-05,100,110,95,105,1000,105000\n"
            "AAA,2026-01-06,100,110,95,105,1000,105000\n"
            "ZZZ,2026-01-05,100,110,95,105,1000,105000\n"
        )
        report = self.run_csv(body)
        self.assertEqual(report.skipped, 1)
        self.assertFalse(Security.objects.filter(symbol="ZZZ").exists())

    def test_mostly_bad_file_is_aborted_and_saves_nothing(self):
        before = MarketData.objects.count()
        body = self.HEADER + (
            "AAA,2026-01-05,100,110,95,105,1000,105000\n"
            "AAA,not-a-date,100,110,95,105,1000,105000\n"
            "AAA,2026-01-07,-1,110,95,105,1000,105000\n"
        )
        report = self.run_csv(body)
        self.assertEqual(report.status, "FAILED")
        self.assertEqual(MarketData.objects.count(), before)

    def test_unreadable_source_changes_nothing(self):
        from market.models import ImportRun
        from market.scraper.pipeline import run_import
        from market.scraper.sources import CsvFileSource
        before = MarketData.objects.count()
        report = run_import(CsvFileSource("/no/such/file.csv"))
        self.assertEqual(report.status, "FAILED")
        self.assertEqual(MarketData.objects.count(), before)
        self.assertEqual(ImportRun.objects.get().status, "FAILED")

    def test_future_date_and_comma_numbers(self):
        from datetime import date
        report = self.run_csv(
            self.HEADER + 'AAA,2026-01-05,"1,000.50","1,100",950,"1,050",1000,\n'
            "AAA,2999-01-01,100,110,95,105,1000,105000\n",
            today=date(2026, 1, 31),
        )
        self.assertEqual((report.inserted, report.skipped), (1, 1))
        data = MarketData.objects.get(security=self.sec, trading_date="2026-01-05")
        self.assertEqual(data.open_price, Decimal("1000.50"))
        self.assertEqual(data.turnover, Decimal("1050000.00"))  # computed: close x volume

    def test_html_table_parser(self):
        from market.scraper.sources import rows_from_html
        html = ("<table><tr><th>Symbol</th><th>LTP</th></tr>"
                "<tr><td>AAA</td><td>105</td></tr><tr><td>BBB</td><td>9</td></tr></table>")
        rows = rows_from_html(html)
        self.assertEqual(rows, [{"Symbol": "AAA", "LTP": "105"}, {"Symbol": "BBB", "LTP": "9"}])

    def test_page_without_table_is_an_error(self):
        from market.scraper.sources import SourceError, rows_from_html
        with self.assertRaises(SourceError):
            rows_from_html("<html><body>No table</body></html>")

    def test_management_command(self):
        import os, tempfile
        from io import StringIO
        from django.core.management import call_command
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False) as handle:
            handle.write(self.HEADER + "AAA,2026-01-05,100,110,95,105,1000,105000\n")
        out = StringIO()
        call_command("import_market_data", csv=handle.name, stdout=out)
        os.unlink(handle.name)
        self.assertIn("1 added", out.getvalue())


class StatusEndpointTests(BaseCase):
    def test_status_endpoint_runs_the_whole_lifecycle(self):
        self.login("inv1")
        oid = self.client.post("/api/v1/trading/orders/", self.order_payload(), format="json").data["id"]
        self.login("brk1")
        url = f"/api/v1/broker/orders/{oid}/status/"
        self.assertEqual(self.client.post(url, {"status": "SUBMITTED"}, format="json").data["status"], "SUBMITTED")
        done = self.client.post(url, {"status": "EXECUTED"}, format="json")
        self.assertEqual(done.data["status"], "EXECUTED")
        self.assertEqual(self.client.post(url, {"status": "REJECTED"}, format="json").status_code, 400)
        self.assertEqual(self.client.post(url, {"status": "PENDING"}, format="json").status_code, 400)

    def place_order(self, **o):
        self.login("inv1")
        oid = self.client.post("/api/v1/trading/orders/", self.order_payload(**o), format="json").data["id"]
        self.login("brk1")
        return oid, f"/api/v1/broker/orders/{oid}/status/"

    def test_pending_goes_straight_to_executed(self):
        oid, url = self.place_order()
        done = self.client.post(url, {"status": "EXECUTED"}, format="json")
        self.assertEqual(done.data["status"], "EXECUTED", done.content)
        self.assertEqual(Trade.objects.get(order_id=oid).quantity, Decimal("10"))

    def test_partial_fills_half_then_executed_fills_rest(self):
        oid, url = self.place_order(quantity="9")
        part = self.client.post(url, {"status": "PARTIALLY_EXECUTED"}, format="json")
        self.assertEqual(part.data["status"], "PARTIALLY_EXECUTED", part.content)
        self.assertEqual(Trade.objects.get(order_id=oid).quantity, Decimal("4"))
        done = self.client.post(url, {"status": "EXECUTED"}, format="json")
        self.assertEqual(done.data["status"], "EXECUTED")
        self.assertEqual(sum(t.quantity for t in Trade.objects.filter(order_id=oid)), Decimal("9"))

    def test_broker_can_cancel_pending_and_partial_not_final(self):
        oid, url = self.place_order()
        self.assertEqual(self.client.post(url, {"status": "CANCELLED", "reason": "Client asked"}, format="json").data["status"], "CANCELLED")
        self.assertEqual(self.client.post(url, {"status": "EXECUTED"}, format="json").status_code, 400)
        oid2, url2 = self.place_order(quantity="8")
        self.client.post(url2, {"status": "PARTIALLY_EXECUTED"}, format="json")
        self.assertEqual(self.client.post(url2, {"status": "CANCELLED"}, format="json").data["status"], "CANCELLED")
        actions = [a.action for a in __import__("broker_portal.models", fromlist=["x"]).BrokerActivity.objects.filter(order_id=oid2)]
        self.assertIn("CANCELLED", actions)

    def test_partial_cannot_be_rejected(self):
        oid, url = self.place_order(quantity="8")
        self.client.post(url, {"status": "PARTIALLY_EXECUTED"}, format="json")
        self.assertEqual(self.client.post(url, {"status": "REJECTED"}, format="json").status_code, 400)

    def test_status_reject_with_reason(self):
        self.login("inv1")
        oid = self.client.post("/api/v1/trading/orders/", self.order_payload(), format="json").data["id"]
        self.login("brk1")
        self.client.post(f"/api/v1/broker/orders/{oid}/status/", {"status": "REJECTED", "reason": "No"}, format="json")
        self.assertEqual(Order.objects.get(pk=oid).rejection_reason, "No")


class SecurityPriceFieldsTests(BaseCase):
    def test_security_list_has_last_close_and_change(self):
        self.login("inv1")
        row = self.client.get("/api/v1/market/securities/").data["results"][0]
        # Fixture closes: yesterday 101, two days ago 102, three days ago 103.
        self.assertEqual(row["last_close"], "101.00")
        self.assertEqual(row["change_percent"], round((101 - 102) / 102 * 100, 2))
        self.assertIsNotNone(row["close_date"])

    def test_security_without_history_has_nulls(self):
        MarketData.objects.all().delete()
        self.login("inv1")
        row = self.client.get("/api/v1/market/securities/").data["results"][0]
        self.assertIsNone(row["last_close"])
        self.assertIsNone(row["change_percent"])

    def test_detail_has_fields_too(self):
        self.login("inv1")
        row = self.client.get(f"/api/v1/market/securities/{self.sec.pk}/").data
        self.assertEqual(row["last_close"], "101.00")


class AdminCsvUploadTests(BaseCase):
    def setUp(self):
        super().setUp()
        self.admin_user = User.objects.create_superuser("root", "r@x.com", PASSWORD)
        self.client.force_login(self.admin_user)  # session login for the admin site

    def upload(self, text, name="p.csv"):
        from django.core.files.uploadedfile import SimpleUploadedFile
        return self.client.post(
            "/admin/market/importrun/upload/",
            {"file": SimpleUploadedFile(name, text.encode())}, follow=True,
        )

    def test_upload_page_and_button_render(self):
        self.assertContains(self.client.get("/admin/market/importrun/upload/"), "CSV file")
        self.assertContains(self.client.get("/admin/market/importrun/"), "Import from CSV")

    def test_upload_imports_rows(self):
        header = "symbol,date,open,high,low,close,volume\n"
        response = self.upload(header + "AAA,2026-01-05,100,110,95,105,1000\n")
        self.assertContains(response, "1 added")
        self.assertTrue(MarketData.objects.filter(security=self.sec, trading_date="2026-01-05").exists())

    def test_bad_upload_saves_nothing_and_says_so(self):
        before = MarketData.objects.count()
        response = self.upload("not,a,price,file\n1,2,3,4\n")
        self.assertContains(response, "FAILED")
        self.assertEqual(MarketData.objects.count(), before)

    def test_non_staff_cannot_upload(self):
        self.client.logout()
        self.login("inv1")
        self.assertIn(self.client.get("/admin/market/importrun/upload/").status_code, (302, 403))


class BrokerScreenFieldsTests(BaseCase):
    def test_profile_has_username_and_investor_count(self):
        self.login("brk1")
        data = self.client.get("/api/v1/broker/profile/").data
        self.assertEqual(data["username"], "brk1")
        self.assertEqual(data["assigned_investors"], 1)

    def test_investor_row_has_account_email_and_counts(self):
        self.login("brk1")
        row = self.client.get("/api/v1/broker/investors/").data["results"][0]
        self.assertEqual(row["account_number"], "A1")
        self.assertIn("email", row)
        self.assertIsNotNone(row["assigned_since"])
        self.assertEqual(row["holdings_count"], 0)
        detail = self.client.get("/api/v1/broker/investors/INV1/").data
        self.assertEqual(detail["account_number"], "A1")

    def test_account_row_counts_open_orders(self):
        self.login("inv1")
        self.client.post("/api/v1/trading/orders/", self.order_payload(), format="json")
        self.login("brk1")
        row = self.client.get("/api/v1/broker/accounts/").data["results"][0]
        self.assertEqual(row["open_orders"], 1)
        self.assertEqual(row["client_id"], "INV1")
        self.assertTrue(row["investor_name"])

    def test_dashboard_counts_securities(self):
        self.login("brk1")
        self.assertEqual(self.client.get("/api/v1/broker/dashboard/").data["securities"], 1)

    def test_broker_securities_have_last_close_and_active(self):
        self.login("brk1")
        row = self.client.get("/api/v1/broker/securities/").data["results"][0]
        self.assertEqual(row["last_close"], "101.00")
        self.assertTrue(row["is_active"])

    def test_broker_market_data_all_securities_with_symbol_filter(self):
        self.login("brk1")
        data = self.client.get("/api/v1/broker/market-data/").data
        self.assertEqual(data["count"], 3)
        self.assertEqual(data["results"][0]["symbol"], "AAA")
        none = self.client.get("/api/v1/broker/market-data/?symbol=ZZZ").data
        self.assertEqual(none["count"], 0)
        self.login("brk2")
        self.assertEqual(self.client.get("/api/v1/broker/market-data/").data["count"], 0)

    def test_orders_filter_by_client_id(self):
        self.login("inv1")
        self.client.post("/api/v1/trading/orders/", self.order_payload(), format="json")
        self.login("brk1")
        self.assertEqual(self.client.get("/api/v1/broker/orders/?client_id=INV1").data["count"], 1)
        self.assertEqual(self.client.get("/api/v1/broker/orders/?client_id=INV2").data["count"], 0)


class ChangePasswordTests(BaseCase):
    URL = "/api/v1/auth/password/"

    def test_wrong_current_password_refused(self):
        self.login("inv1")
        response = self.client.post(self.URL, {"current_password": "nope", "new_password": "Brand-New-77x"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("current_password", response.data)

    def test_weak_new_password_refused(self):
        self.login("inv1")
        for weak in ("12345678", "short", "password"):
            response = self.client.post(self.URL, {"current_password": PASSWORD, "new_password": weak}, format="json")
            self.assertEqual(response.status_code, 400, weak)
            self.assertIn("new_password", response.data)

    def test_change_works_old_password_stops_and_new_tokens_work(self):
        self.login("inv1")
        old_refresh = self.client.post("/api/v1/auth/login/", {"username": "inv1", "password": PASSWORD}, format="json").data["refresh"]
        response = self.client.post(self.URL, {"current_password": PASSWORD, "new_password": "Brand-New-77x"}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertIn("access", response.data)
        # The new tokens work.
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
        self.assertEqual(self.client.get("/api/v1/auth/me/").status_code, 200)
        # Old password no longer logs in; the new one does.
        self.client.credentials()
        self.assertEqual(self.client.post("/api/v1/auth/login/", {"username": "inv1", "password": PASSWORD}, format="json").status_code, 401)
        self.assertEqual(self.client.post("/api/v1/auth/login/", {"username": "inv1", "password": "Brand-New-77x"}, format="json").status_code, 200)
        # An older refresh token is dead.
        self.assertEqual(self.client.post("/api/v1/auth/refresh/", {"refresh": old_refresh}, format="json").status_code, 401)

    def test_needs_sign_in(self):
        self.client.credentials()
        self.assertEqual(self.client.post(self.URL, {"current_password": "a", "new_password": "b"}, format="json").status_code, 401)

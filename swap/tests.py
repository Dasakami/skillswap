from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.test import APITestCase

from .models import Category, Offer, Report, Request, Review, Slot, User

PW = "pass12345"


def iso(dt):
    return dt.isoformat()


class Base(APITestCase):
    def setUp(self):
        self.cat = Category.objects.create(name="Python", slug="python")
        self.cat2 = Category.objects.create(name="Гитара", slug="guitar")
        self.author = User.objects.create_user("author", "a@x.io", PW, first_name="Автор")
        self.student = User.objects.create_user("student", "s@x.io", PW, first_name="Ученик")
        self.student2 = User.objects.create_user("student2", "s2@x.io", PW)
        self.outsider = User.objects.create_user("outsider", "o@x.io", PW)
        self.mod = User.objects.create_user("mod", "m@x.io", PW, role="moderator")
        self.offer = Offer.objects.create(
            author=self.author, category=self.cat, title="Основы Python", description="Разберём основы",
            level="beginner", duration_minutes=60, format="online")
        now = timezone.now()
        self.slot = Slot.objects.create(offer=self.offer, start_at=now + timedelta(days=1),
                                        end_at=now + timedelta(days=1, hours=1))

    def as_(self, user):
        self.client.force_authenticate(user)
        return self.client

    def anon(self):
        self.client.force_authenticate(None)
        return self.client

    def make_request(self, student=None, slot=None, status="pending"):
        return Request.objects.create(slot=slot or self.slot, student=student or self.student, status=status)

    def start_meeting(self, req):
        """Имитирует наступление времени встречи."""
        past = timezone.now() - timedelta(hours=2)
        Slot.objects.filter(pk=req.slot_id).update(start_at=past, end_at=past + timedelta(hours=1))


class FullScenarioTests(Base):
    def test_create_offer_request_accept_chat_complete_review(self):
        # автор создаёт предложение со слотом
        now = timezone.now()
        r = self.as_(self.author).post("/api/offers", {
            "category": self.cat.id, "title": "Django", "description": "ORM и DRF", "level": "intermediate",
            "duration_minutes": 60, "format": "both",
            "slots": [{"start_at": iso(now + timedelta(days=2)), "end_at": iso(now + timedelta(days=2, hours=1))}],
        }, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        slot_id = r.data["slots"][0]["id"]

        # второй аккаунт подаёт заявку
        r = self.as_(self.student).post(f"/api/slots/{slot_id}/requests", {"message": "Привет"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        req_id = r.data["id"]

        # до принятия чата нет
        self.assertEqual(self.as_(self.student).get(f"/api/requests/{req_id}/messages").status_code, 409)

        # автор принимает
        r = self.as_(self.author).post(f"/api/requests/{req_id}/accept")
        self.assertEqual((r.status_code, r.data["status"]), (200, "accepted"))

        # обмен сообщениями
        self.assertEqual(self.as_(self.student).post(f"/api/requests/{req_id}/messages", {"text": "Здравствуйте"}, format="json").status_code, 201)
        self.assertEqual(self.as_(self.author).post(f"/api/requests/{req_id}/messages", {"text": "Добрый день"}, format="json").status_code, 201)
        r = self.as_(self.student).get(f"/api/requests/{req_id}/messages")
        self.assertEqual([m["text"] for m in r.data["results"]], ["Здравствуйте", "Добрый день"])

        # завершить раньше времени нельзя, после начала — можно
        self.assertEqual(self.as_(self.author).post(f"/api/requests/{req_id}/complete").status_code, 409)
        self.start_meeting(Request.objects.get(pk=req_id))
        r = self.as_(self.author).post(f"/api/requests/{req_id}/complete")
        self.assertEqual((r.status_code, r.data["status"]), (200, "completed"))

        # отзыв
        r = self.as_(self.student).post(f"/api/requests/{req_id}/review", {"score": 5, "text": "Супер"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)


class SlotBookingTests(Base):
    def test_cannot_request_own_offer(self):
        r = self.as_(self.author).post(f"/api/slots/{self.slot.id}/requests", {}, format="json")
        self.assertEqual(r.status_code, 403)

    def test_duplicate_active_request_is_conflict(self):
        c = self.as_(self.student)
        self.assertEqual(c.post(f"/api/slots/{self.slot.id}/requests", {}, format="json").status_code, 201)
        r = c.post(f"/api/slots/{self.slot.id}/requests", {}, format="json")
        self.assertEqual(r.status_code, 409)
        self.assertIn("уже", r.data["detail"])

    def test_second_accept_on_taken_slot_is_impossible(self):
        r1, r2 = self.make_request(self.student), self.make_request(self.student2)
        c = self.as_(self.author)
        self.assertEqual(c.post(f"/api/requests/{r1.id}/accept").status_code, 200)
        r2.refresh_from_db()
        self.assertEqual(r2.status, "rejected")  # остальные ожидающие отклонены автоматически
        self.assertEqual(c.post(f"/api/requests/{r2.id}/accept").status_code, 409)

    def test_new_request_on_taken_slot_is_conflict(self):
        self.make_request(self.student, status="accepted")
        r = self.as_(self.student2).post(f"/api/slots/{self.slot.id}/requests", {}, format="json")
        self.assertEqual(r.status_code, 409)

    def test_db_rejects_two_booked_requests_per_slot(self):
        self.make_request(self.student, status="accepted")
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_request(self.student2, status="accepted")

    def test_cancel_frees_slot(self):
        req = self.make_request(self.student, status="accepted")
        self.assertEqual(self.as_(self.student).post(f"/api/requests/{req.id}/cancel").status_code, 200)
        self.assertEqual(self.as_(self.student2).post(f"/api/slots/{self.slot.id}/requests", {}, format="json").status_code, 201)

    def test_cannot_cancel_after_start(self):
        req = self.make_request(status="accepted")
        self.start_meeting(req)
        self.assertEqual(self.as_(self.student).post(f"/api/requests/{req.id}/cancel").status_code, 409)

    def test_cannot_request_past_slot(self):
        self.start_meeting(self.make_request(self.student2, status="rejected"))
        self.assertEqual(self.as_(self.student).post(f"/api/slots/{self.slot.id}/requests", {}, format="json").status_code, 409)


class PermissionTests(Base):
    def test_unauthenticated_gets_401(self):
        self.assertEqual(self.anon().post("/api/offers", {}, format="json").status_code, 401)
        self.assertEqual(self.anon().get("/api/requests").status_code, 401)

    def test_guest_can_browse_catalog(self):
        r = self.anon().get("/api/offers")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["count"], 1)

    def test_only_author_can_accept_reject_complete(self):
        req = self.make_request()
        for who in (self.student, self.outsider):
            for act in ("accept", "reject", "complete"):
                self.assertEqual(self.as_(who).post(f"/api/requests/{req.id}/{act}").status_code, 403, (who, act))

    def test_outsider_cannot_read_messages_or_send(self):
        req = self.make_request(status="accepted")
        self.assertEqual(self.as_(self.outsider).get(f"/api/requests/{req.id}/messages").status_code, 403)
        self.assertEqual(self.as_(self.outsider).post(f"/api/requests/{req.id}/messages", {"text": "hi"}, format="json").status_code, 403)
        self.assertEqual(self.as_(self.outsider).get(f"/api/requests/{req.id}").status_code, 403)

    def test_contacts_visible_only_to_confirmed_partner(self):
        self.author.profile.contact = "@author_tg"
        self.author.profile.save()
        url = f"/api/users/{self.author.id}"
        self.assertIsNone(self.anon().get(url).data["contact"])
        self.assertIsNone(self.as_(self.outsider).get(url).data["contact"])
        self.make_request(self.student, status="pending")
        self.assertIsNone(self.as_(self.student).get(url).data["contact"])  # заявка ещё не принята
        Request.objects.filter(student=self.student).update(status="accepted")
        self.assertEqual(self.as_(self.student).get(url).data["contact"], "@author_tg")
        self.assertEqual(self.as_(self.author).get(url).data["contact"], "@author_tg")

    def test_role_cannot_be_set_via_api(self):
        r = self.anon().post("/api/auth/register", {"username": "new", "email": "n@x.io", "password": "Str0ng-pass-77",
                                                    "first_name": "Новый", "role": "admin"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(User.objects.get(username="new").role, "participant")
        self.assertEqual(self.as_(self.student).patch("/api/me", {"role": "admin"}, format="json").status_code, 200)
        self.student.refresh_from_db()
        self.assertEqual(self.student.role, "participant")

    def test_cannot_edit_foreign_offer(self):
        r = self.as_(self.student).patch(f"/api/offers/{self.offer.id}", {"title": "Взлом"}, format="json")
        self.assertEqual(r.status_code, 403)


class StatusTransitionTests(Base):
    def test_illegal_transitions_return_409(self):
        c = self.as_(self.author)
        for status in ("accepted", "rejected", "cancelled", "completed"):
            req = self.make_request(self.student2, status=status)
            Request.objects.filter(pk=req.pk).update(status=status)
            self.assertEqual(c.post(f"/api/requests/{req.id}/accept").status_code, 409, status)
            req.delete()
        pending = self.make_request()
        self.assertEqual(c.post(f"/api/requests/{pending.id}/complete").status_code, 409)

    def test_author_cannot_cancel_pending_but_rejects(self):
        req = self.make_request()
        self.assertEqual(self.as_(self.author).post(f"/api/requests/{req.id}/cancel").status_code, 403)
        self.assertEqual(self.as_(self.author).post(f"/api/requests/{req.id}/reject").status_code, 200)

    def test_missing_objects_404(self):
        self.assertEqual(self.as_(self.author).post("/api/requests/99999/accept").status_code, 404)
        self.assertEqual(self.as_(self.student).post("/api/slots/99999/requests", {}, format="json").status_code, 404)


class ReviewTests(Base):
    def test_review_rules(self):
        req = self.make_request(status="accepted")
        url = f"/api/requests/{req.id}/review"
        body = {"score": 4, "text": "ок"}
        # до завершения нельзя
        self.assertEqual(self.as_(self.student).post(url, body, format="json").status_code, 409)
        Request.objects.filter(pk=req.pk).update(status="completed")
        # автор не может, посторонний не может
        self.assertEqual(self.as_(self.author).post(url, body, format="json").status_code, 403)
        self.assertEqual(self.as_(self.outsider).post(url, body, format="json").status_code, 403)
        # невалидная оценка
        for bad in (0, 6, "x"):
            self.assertEqual(self.as_(self.student).post(url, {"score": bad}, format="json").status_code, 400)
        # ученик — один раз
        self.assertEqual(self.as_(self.student).post(url, body, format="json").status_code, 201)
        r = self.as_(self.student).post(url, body, format="json")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(Review.objects.count(), 1)

    def test_db_rejects_score_out_of_range(self):
        req = self.make_request(status="completed")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Review.objects.create(request=req, author=self.student, score=9)


class OfferTests(Base):
    def test_validation_errors_are_per_field(self):
        r = self.as_(self.author).post("/api/offers", {"title": "", "duration_minutes": 5}, format="json")
        self.assertEqual(r.status_code, 400)
        for f in ("title", "description", "level", "duration_minutes", "category", "format"):
            self.assertIn(f, r.data["errors"])

    def test_slot_in_past_rejected(self):
        past = timezone.now() - timedelta(days=1)
        r = self.as_(self.author).post(f"/api/offers/{self.offer.id}/slots",
                                       {"start_at": iso(past), "end_at": iso(past + timedelta(hours=1))}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_archive_blocks_new_requests_keeps_existing(self):
        existing = self.make_request(self.student)
        self.assertEqual(self.as_(self.author).post(f"/api/offers/{self.offer.id}/archive").status_code, 200)
        self.assertEqual(self.as_(self.student2).post(f"/api/slots/{self.slot.id}/requests", {}, format="json").status_code, 409)
        self.assertEqual(self.as_(self.author).post(f"/api/requests/{existing.id}/accept").status_code, 200)
        existing.refresh_from_db()
        self.assertEqual(existing.status, "accepted")
        self.assertEqual(self.as_(self.student).post(f"/api/requests/{existing.id}/messages", {"text": "всё в силе?"}, format="json").status_code, 201)
        self.assertEqual(self.anon().get("/api/offers").data["count"], 0)  # из каталога пропало
        self.assertEqual(self.as_(self.author).get("/api/offers/mine").data["count"], 1)

    def test_filters_and_search(self):
        Offer.objects.create(author=self.author, category=self.cat2, title="Аккорды", description="гитара с нуля",
                             level="advanced", duration_minutes=45, format="offline")
        c = self.anon()
        self.assertEqual(c.get("/api/offers?q=ккорд").data["count"], 1)
        self.assertEqual(c.get(f"/api/offers?category={self.cat.id}").data["count"], 1)
        self.assertEqual(c.get("/api/offers?level=advanced").data["count"], 1)
        self.assertEqual(c.get("/api/offers?format=online").data["count"], 1)
        self.assertEqual(c.get("/api/offers?format=offline").data["count"], 1)
        self.assertEqual(c.get("/api/offers?page_size=1").data["next"] is not None, True)

    def test_favorites(self):
        c = self.as_(self.student)
        self.assertEqual(c.post(f"/api/offers/{self.offer.id}/favorite").status_code, 201)
        self.assertEqual(c.get("/api/offers/favorites").data["count"], 1)
        self.assertTrue(c.get(f"/api/offers/{self.offer.id}").data["is_favorite"])
        self.assertEqual(self.as_(self.author).post(f"/api/offers/{self.offer.id}/favorite").status_code, 400)  # своё нельзя
        self.assertEqual(self.as_(self.student).delete(f"/api/offers/{self.offer.id}/favorite").status_code, 200)
        self.assertEqual(self.as_(self.student).get("/api/offers/favorites").data["count"], 0)


class ModerationTests(Base):
    def test_report_and_hide_flow(self):
        r = self.as_(self.student).post(f"/api/offers/{self.offer.id}/report", {"reason": "Спам и реклама"}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(self.as_(self.student).post(f"/api/offers/{self.offer.id}/report", {"reason": "Спам и реклама"}, format="json").status_code, 409)
        rid = Report.objects.get().id

        # обычный участник не видит и не обрабатывает жалобы
        self.assertEqual(self.as_(self.student).get("/api/moderation/reports").status_code, 403)
        self.assertEqual(self.as_(self.student).post(f"/api/moderation/reports/{rid}/resolve", {"action": "hide", "reason": "x"}, format="json").status_code, 403)

        # модератор: причина обязательна
        c = self.as_(self.mod)
        self.assertEqual(c.get("/api/moderation/reports").data["count"], 1)
        r = c.post(f"/api/moderation/reports/{rid}/resolve", {"action": "hide"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("reason", r.data["errors"])
        r = c.post(f"/api/moderation/reports/{rid}/resolve", {"action": "hide", "reason": "Нарушает правила"}, format="json")
        self.assertEqual(r.status_code, 200)

        self.offer.refresh_from_db()
        self.assertEqual(self.offer.status, "hidden")
        self.assertEqual(self.anon().get("/api/offers").data["count"], 0)
        self.assertEqual(self.anon().get(f"/api/offers/{self.offer.id}").status_code, 404)
        self.assertEqual(self.as_(self.author).get(f"/api/offers/{self.offer.id}").data["hidden_reason"], "Нарушает правила")
        self.assertEqual(self.as_(self.student).post(f"/api/slots/{self.slot.id}/requests", {}, format="json").status_code, 404)
        self.assertEqual(self.as_(self.mod).post(
            f"/api/moderation/reports/{rid}/resolve",
            {"action": "dismiss", "reason": "Повторная обработка"},
            format="json",
        ).status_code, 409)


class InfrastructureTests(Base):
    def test_health_ok(self):
        r = self.anon().get("/api/health")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"status": "ok", "db": True})

    def test_login_is_throttled(self):
        from django.core.cache import cache
        from rest_framework.settings import api_settings
        from rest_framework.throttling import ScopedRateThrottle

        cache.clear()
        old = ScopedRateThrottle.THROTTLE_RATES
        ScopedRateThrottle.THROTTLE_RATES = {**api_settings.DEFAULT_THROTTLE_RATES, "auth": "3/min"}
        try:
            codes = [self.anon().post("/api/auth/login", {"username": "author", "password": "wrong"}).status_code
                     for _ in range(4)]
        finally:
            ScopedRateThrottle.THROTTLE_RATES = old
            cache.clear()
        self.assertEqual(codes[:3], [400, 400, 400])
        self.assertEqual(codes[3], 429)


class GoogleLoginTests(Base):
    """Проверка токена у Google подменяется: тестируем логику привязки и создания аккаунтов."""

    def claims(self, **kw):
        c = {"iss": "https://accounts.google.com", "sub": "g-123", "email": "new.person@gmail.com",
             "email_verified": True, "given_name": "Новый", "family_name": "Человек"}
        c.update(kw)
        return c

    def google(self, claims):
        from unittest import mock
        with self.settings(GOOGLE_CLIENT_ID="test-client.apps.googleusercontent.com"), \
                mock.patch("google.oauth2.id_token.verify_oauth2_token", return_value=claims):
            return self.anon().post("/api/auth/google", {"credential": "fake.jwt.token"})

    def test_creates_new_user(self):
        r = self.google(self.claims())
        self.assertEqual(r.status_code, 201, r.content)
        self.assertTrue(r.json()["created"])
        u = User.objects.get(email="new.person@gmail.com")
        self.assertEqual((u.username, u.first_name, u.google_sub, u.role), ("new.person", "Новый", "g-123", "participant"))
        self.assertFalse(u.has_usable_password())
        self.assertFalse(r.json()["user"]["has_password"])
        self.assertTrue(r.json()["user"]["google_linked"])

    def test_second_login_returns_same_user(self):
        self.google(self.claims())
        r = self.google(self.claims())
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.json()["created"])
        self.assertEqual(User.objects.filter(google_sub="g-123").count(), 1)

    def test_links_existing_account_by_verified_email(self):
        r = self.google(self.claims(email="S@X.io", sub="g-777"))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["user"]["id"], self.student.id)
        self.student.refresh_from_db()
        self.assertEqual(self.student.google_sub, "g-777")
        self.assertTrue(self.student.has_usable_password())  # старый пароль сохраняется

    def test_unverified_email_rejected(self):
        r = self.google(self.claims(email_verified=False))
        self.assertEqual(r.status_code, 401)
        self.assertFalse(User.objects.filter(email="new.person@gmail.com").exists())

    def test_username_collision(self):
        User.objects.create_user("new.person", "other@x.io", PW)
        self.google(self.claims())
        self.assertTrue(User.objects.filter(username="new.person2", google_sub="g-123").exists())

    def test_blocked_user_cannot_login(self):
        self.student.is_active = False
        self.student.save()
        r = self.google(self.claims(email="s@x.io"))
        self.assertEqual(r.status_code, 403)

    def test_invalid_token(self):
        from unittest import mock
        with self.settings(GOOGLE_CLIENT_ID="cid"), \
                mock.patch("google.oauth2.id_token.verify_oauth2_token", side_effect=ValueError("bad")):
            r = self.anon().post("/api/auth/google", {"credential": "x"})
        self.assertEqual(r.status_code, 401)

    def test_not_configured(self):
        with self.settings(GOOGLE_CLIENT_ID=""):
            r = self.anon().post("/api/auth/google", {"credential": "x"})
            self.assertEqual(r.status_code, 400)
            self.assertIsNone(self.anon().get("/api/config").json()["google_client_id"])


class AdminApiTests(Base):
    def setUp(self):
        super().setUp()
        self.admin = User.objects.create_user("boss", "boss@x.io", PW, role="admin")
        self.root = User.objects.create_superuser("root", "root@x.io", PW)

    def test_only_admin_role_has_access(self):
        urls = ["/api/admin/stats", "/api/admin/users", "/api/admin/categories", "/api/admin/offers"]
        for url in urls:
            self.assertEqual(self.anon().get(url).status_code, 401, url)
            self.assertEqual(self.as_(self.student).get(url).status_code, 403, url)
            self.assertEqual(self.as_(self.mod).get(url).status_code, 403, url)  # модератор — не админ
            self.assertEqual(self.as_(self.admin).get(url).status_code, 200, url)
            self.assertEqual(self.as_(self.root).get(url).status_code, 200, url)

    def test_stats(self):
        req = self.make_request(status="completed")
        Review.objects.create(request=req, author=self.student, score=4)
        d = self.as_(self.admin).get("/api/admin/stats").json()
        self.assertEqual(d["users"]["total"], 7)
        self.assertEqual(d["users"]["by_role"]["moderator"], 1)
        self.assertEqual(d["offers"]["by_status"]["active"], 1)
        self.assertEqual(d["requests"]["by_status"]["completed"], 1)
        self.assertEqual(d["reviews"], {"count": 1, "avg": 4.0})
        self.assertEqual(len(d["registrations"]), 14)
        self.assertEqual(d["top_authors"][0]["id"], self.author.id)

    def test_user_search_and_filters(self):
        c = self.as_(self.admin)
        self.assertEqual([u["username"] for u in c.get("/api/admin/users?q=student2").json()["results"]], ["student2"])
        self.assertEqual(c.get("/api/admin/users?role=moderator").json()["count"], 1)
        self.student.is_active = False
        self.student.save()
        self.assertEqual(c.get("/api/admin/users?is_active=false").json()["count"], 1)

    def test_change_role_and_block(self):
        from rest_framework.authtoken.models import Token
        Token.objects.create(user=self.student)
        c = self.as_(self.admin)
        r = c.patch(f"/api/admin/users/{self.student.id}", {"role": "moderator", "is_active": False}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.student.refresh_from_db()
        self.assertEqual((self.student.role, self.student.is_active), ("moderator", False))
        self.assertFalse(Token.objects.filter(user=self.student).exists())
        # заблокированный не может войти
        r = self.anon().post("/api/auth/login", {"username": "student", "password": PW})
        self.assertEqual(r.status_code, 400)

    def test_username_and_email_are_read_only(self):
        self.as_(self.admin).patch(f"/api/admin/users/{self.student.id}", {"username": "hacked", "email": "h@x.io"}, format="json")
        self.student.refresh_from_db()
        self.assertEqual((self.student.username, self.student.email), ("student", "s@x.io"))

    def test_cannot_change_self_or_superuser(self):
        c = self.as_(self.admin)
        self.assertEqual(c.patch(f"/api/admin/users/{self.admin.id}", {"is_active": False}, format="json").status_code, 403)
        self.assertEqual(c.patch(f"/api/admin/users/{self.root.id}", {"role": "participant"}, format="json").status_code, 403)
        self.assertEqual(self.as_(self.root).patch(f"/api/admin/users/{self.admin.id}", {"role": "moderator"},
                                                   format="json").status_code, 200)

    def test_invalid_role(self):
        r = self.as_(self.admin).patch(f"/api/admin/users/{self.student.id}", {"role": "god"}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_categories_crud(self):
        c = self.as_(self.admin)
        r = c.post("/api/admin/categories", {"name": "Music Theory"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["slug"], "music-theory")
        cid = r.json()["id"]
        self.assertEqual(c.post("/api/admin/categories", {"name": "music theory"}, format="json").status_code, 400)
        r = c.patch(f"/api/admin/categories/{cid}", {"name": "Теория музыки"}, format="json")
        self.assertEqual(r.json()["name"], "Теория музыки")
        self.assertEqual(r.json()["slug"], "music-theory")  # slug не меняется при переименовании
        self.assertEqual(c.delete(f"/api/admin/categories/{cid}").status_code, 204)
        # категорию с предложениями удалить нельзя
        self.assertEqual(c.delete(f"/api/admin/categories/{self.cat.id}").status_code, 409)

    def test_cyrillic_category_gets_slug(self):
        r = self.as_(self.admin).post("/api/admin/categories", {"name": "Шахматы"}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertTrue(r.json()["slug"])

    def test_offers_list_includes_hidden(self):
        Offer.objects.filter(pk=self.offer.pk).update(status="hidden")
        d = self.as_(self.admin).get("/api/admin/offers?status=hidden").json()
        self.assertEqual(d["count"], 1)
        self.assertEqual(d["results"][0]["id"], self.offer.id)

    def test_me_exposes_is_admin(self):
        self.assertTrue(self.as_(self.admin).get("/api/me").json()["is_admin"])
        self.assertFalse(self.as_(self.mod).get("/api/me").json()["is_admin"])


class LastLoginTests(Base):
    def test_login_updates_last_login(self):
        self.assertIsNone(self.student.last_login)
        self.anon().post("/api/auth/login", {"username": "student", "password": PW})
        self.student.refresh_from_db()
        self.assertIsNotNone(self.student.last_login)


class DjangoAdminSmokeTests(Base):
    def test_changelists_and_forms_open(self):
        from django.contrib import admin as dj_admin
        from django.test import Client
        root = User.objects.create_superuser("root", "root@x.io", PW)
        req = self.make_request(status="completed")
        Review.objects.create(request=req, author=self.student, score=5)
        Report.objects.create(reporter=self.student, offer=self.offer, reason="Тестовая жалоба")
        c = Client()
        c.force_login(root)
        for model in dj_admin.site._registry:
            base = f"/admin/{model._meta.app_label}/{model._meta.model_name}/"
            self.assertEqual(c.get(base).status_code, 200, base)
            self.assertEqual(c.get(base + "?q=test").status_code, 200, base)
            obj = model.objects.first()
            if obj is not None:
                self.assertEqual(c.get(f"{base}{obj.pk}/change/").status_code, 200, base)

    def test_block_action_skips_self(self):
        from django.test import Client
        root = User.objects.create_superuser("root", "root@x.io", PW)
        c = Client()
        c.force_login(root)
        c.post("/admin/swap/user/", {"action": "block_users", "_selected_action": [root.pk, self.student.pk]})
        root.refresh_from_db()
        self.student.refresh_from_db()
        self.assertTrue(root.is_active)
        self.assertFalse(self.student.is_active)


class PasswordChangeTests(Base):
    def test_change_password_rotates_token(self):
        from rest_framework.authtoken.models import Token
        old = Token.objects.create(user=self.student)
        r = self.as_(self.student).post("/api/me/password", {"current_password": PW, "new_password": "N3w-strong-pass"})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertNotEqual(r.json()["token"], old.key)
        self.assertFalse(Token.objects.filter(key=old.key).exists())
        self.student.refresh_from_db()
        self.assertTrue(self.student.check_password("N3w-strong-pass"))

    def test_wrong_current_password(self):
        r = self.as_(self.student).post("/api/me/password", {"current_password": "nope", "new_password": "N3w-strong-pass"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("current_password", r.json()["errors"])

    def test_weak_new_password(self):
        r = self.as_(self.student).post("/api/me/password", {"current_password": PW, "new_password": "12345678"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("new_password", r.json()["errors"])

    def test_google_user_sets_first_password(self):
        self.student.set_unusable_password()
        self.student.save()
        r = self.as_(self.student).post("/api/me/password", {"new_password": "N3w-strong-pass"})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertTrue(r.json()["user"]["has_password"])

    def test_requires_auth(self):
        self.assertEqual(self.anon().post("/api/me/password", {"new_password": "x"}).status_code, 401)

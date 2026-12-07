import pytest
from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.test import Client
from django.urls import reverse

from cviky.models import Completion, Exercise, PushSubscription, ReminderSent, Series, SeriesExercise

User = get_user_model()
PASSWORD = "SilneHeslo123"


def _fill(user, n):
    exercise = Exercise.objects.create(user=user, title=f"cvik {n}", original_text="diktat")
    series = Series.objects.create(user=user, name=f"serie {n}")
    SeriesExercise.objects.create(series=series, exercise=exercise)
    Completion.objects.create(user=user, exercise=exercise, series=series)
    ReminderSent.objects.create(series=series, date="2026-01-01")
    PushSubscription.objects.create(user=user, endpoint=f"https://push.example/{n}", p256dh="k", auth="a")


@pytest.fixture
def user(db):
    user = User.objects.create_user(username="a", password=PASSWORD)
    _fill(user, 1)
    return user


@pytest.fixture
def other(db):
    other = User.objects.create_user(username="b", password=PASSWORD)
    _fill(other, 2)
    return other


def _counts():
    return [m.objects.count() for m in (Exercise, Series, SeriesExercise, Completion, ReminderSent, PushSubscription)]


def test_requires_login(client, user):
    url = reverse("account_delete")
    assert client.get(url).status_code == 302
    assert client.post(url, {"confirm": "SMAZAT"}).status_code == 302
    assert User.objects.filter(pk=user.pk).exists()


def test_profile_links_to_confirmation(client, user):
    client.force_login(user)
    assert reverse("account_delete") in client.get(reverse("profile")).content.decode()


def test_get_shows_confirmation_and_deletes_nothing(client, user):
    client.force_login(user)
    response = client.get(reverse("account_delete"))
    assert response.status_code == 200
    assert "Smazat účet" in response.content.decode()
    assert User.objects.filter(pk=user.pk).exists()
    assert Exercise.objects.filter(user=user).exists()


@pytest.mark.parametrize("word", ["", "ne", "smazat ucet"])
def test_wrong_word_deletes_nothing(client, user, word):
    client.force_login(user)
    response = client.post(reverse("account_delete"), {"confirm": word})
    assert response.status_code == 200
    assert User.objects.filter(pk=user.pk).exists()


def test_delete_removes_user_data_and_keeps_others(client, user, other):
    other_client = Client()
    other_client.force_login(other)
    second_device = Client()
    second_device.force_login(user)
    client.force_login(user)
    before = _counts()

    response = client.post(reverse("account_delete"), {"confirm": "smazat"}, follow=True)

    assert response.redirect_chain[-1][0] == reverse("home")
    assert "Účet i všechna data jsou smazané." in response.content.decode()
    assert not User.objects.filter(pk=user.pk).exists()
    assert User.objects.filter(pk=other.pk).exists()
    assert _counts() == [c // 2 for c in before]
    assert Exercise.objects.filter(user=other).count() == 1
    assert PushSubscription.objects.filter(user=other).count() == 1
    assert "_auth_user_id" not in client.session
    ids = [s.get_decoded().get("_auth_user_id") for s in Session.objects.all()]
    assert str(user.pk) not in ids
    assert str(other.pk) in ids
    assert second_device.get(reverse("profile")).status_code == 302
    assert other_client.get(reverse("profile")).status_code == 200

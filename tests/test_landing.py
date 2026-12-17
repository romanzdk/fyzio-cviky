import html

import pytest

from cviky.backends import MAX_FAILURES, WINDOW_SECONDS
from cviky.models import Exercise, Invite


@pytest.mark.django_db
def test_anonymous_visitor_sees_landing_page(client):
    response = client.get("/")
    assert response.status_code == 200
    page = html.unescape(response.content.decode())
    assert "Přihlásit se" in page and 'href="/prihlaseni/"' in page
    assert "https://romanzdk.com" in page
    assert "mailto:romanzdk@gmail.com" in page
    assert 'class="tabbar"' not in page


@pytest.mark.django_db
def test_email_is_not_in_plain_text_in_the_source(client):
    assert "romanzdk@gmail.com" not in client.get("/").content.decode()


@pytest.mark.django_db
def test_logged_in_user_still_gets_today(client, django_user_model):
    client.force_login(django_user_model.objects.create_user(username="l", password="SilneHeslo123"))
    page = client.get("/").content.decode()
    assert "<h1>Dnes</h1>" in page
    assert "romanzdk.com" not in page


@pytest.mark.django_db
def test_installed_app_goes_straight_to_login_when_logged_out(client):
    response = client.get("/?app")
    assert response.status_code == 302
    assert response.url == "/prihlaseni/"


def test_manifest_starts_installed_app_with_app_flag(client):
    import json

    assert json.loads(client.get("/manifest.webmanifest").content)["start_url"] == "/?app"


@pytest.mark.django_db
@pytest.mark.parametrize("url", ["/cviky/", "/cviky/novy/", "/serie/", "/profil/", "/instalace/", "/hotovo/"])
def test_private_pages_still_require_login(client, url):
    response = client.get(url)
    assert response.status_code == 302
    assert response.url.startswith("/prihlaseni/")


@pytest.mark.django_db
def test_pages_ask_not_to_be_indexed(client):
    for url in ("/", "/prihlaseni/"):
        assert '<meta name="robots" content="noindex, nofollow">' in client.get(url).content.decode()


@pytest.mark.django_db
def test_login_page_links_back_to_landing(client):
    assert 'href="/"' in client.get("/prihlaseni/").content.decode()


@pytest.mark.django_db
def test_landing_shows_sample_exercise_card_with_illustrations(client):
    page = client.get("/").content.decode()
    assert "cviky/body/krk" in page and "cviky/poloha/sed" in page
    assert "Ukázka karty cviku" in page
    assert "Opakování: 10× na každou stranu" in page
    assert page.count("<li>Sedni si") == 1


@pytest.mark.django_db
def test_pages_send_cookieless_visit_counts_to_goatcounter(client):
    tag = 'data-goatcounter="https://cviky.goatcounter.com/count" async src="https://gc.zgo.at/count.v5.js" integrity='
    assert tag in client.get("/").content.decode()
    assert tag in client.get("/prihlaseni/").content.decode()


@pytest.mark.django_db
def test_visit_counts_carry_no_exercise_names_search_words_or_invite_tokens(client, django_user_model):
    invite = Invite.objects.create()
    register = client.get(f"/registrace/{invite.token}/")
    assert """data-goatcounter-settings='{"path": "/register", "title": "register"}'""" in register.content.decode()
    assert register["Referrer-Policy"] == "strict-origin"

    user = django_user_model.objects.create_user("u", password="x")
    client.force_login(user)
    exercise = Exercise.objects.create(user=user, title="Bolavá bederní páteř")
    detail = client.get(f"/cviky/{exercise.pk}/").content.decode()
    assert """data-goatcounter-settings='{"path": "/exercise_detail", "title": "exercise_detail"}'""" in detail
    assert "goatcounter" not in client.get("/cviky/?q=páteř").content.decode()
    # The installed app and reminders open "/?app"; those visits stay counted.
    assert "count.v5.js" in client.get("/?app").content.decode()


@pytest.mark.django_db
def test_pages_send_csp_and_inline_scripts_carry_its_nonce(client):
    response = client.get("/")
    csp = response["Content-Security-Policy"]
    assert "default-src 'self'" in csp
    assert "frame-ancestors 'none'" in csp
    assert "microphone=()" in response["Permissions-Policy"]
    nonce = csp.split("'nonce-")[1].split("'")[0]
    assert response.content.decode().count(f'nonce="{nonce}"') == 2
    assert 'src="//' not in response.content.decode()


@pytest.mark.django_db
def test_privacy_page_is_public_and_linked(client, django_user_model):
    page = html.unescape(client.get("/soukromi/").content.decode())
    facts = ("Roman Žydyk", "mailto:romanzdk@gmail.com", "České republice", "Cloudflare", "OpenRouter", "GoatCounter")
    for fact in (*facts, "uoou.gov.cz"):
        assert fact in page
    assert "standardní smluvní doložky EU (SCC)" in page
    assert 'href="/soukromi/"' in client.get("/").content.decode()
    client.force_login(django_user_model.objects.create_user(username="a", password="SilneHeslo123"))
    assert 'href="/soukromi/"' in client.get("/profil/").content.decode()


def test_favicon_redirects_to_static_icon(client):
    response = client.get("/favicon.ico")
    assert response.status_code == 301
    assert response.url.endswith("cviky/icon-192.png")


@pytest.mark.django_db
def test_missing_page_is_czech_and_links_home(client):
    response = client.get("/neexistuje/")
    assert response.status_code == 404
    html = response.content.decode()
    assert "Stránka nenalezena" in html
    assert 'href="/"' in html


@pytest.mark.django_db
def test_saving_profile_sets_no_extra_cookie(client, django_user_model):
    client.force_login(django_user_model.objects.create_user(username="c", password="SilneHeslo123"))
    response = client.post("/profil/", {"neglect_days": 5})
    assert "messages" not in response.cookies


def test_privacy_page_matches_login_throttle(client):
    page = html.unescape(client.get("/soukromi/").content.decode())
    assert f"nejvýš {WINDOW_SECONDS // 60} minut" in page
    assert f"Po {MAX_FAILURES} chybných pokusech" in page


def test_privacy_page_says_account_can_be_deleted_in_profile(client):
    page = html.unescape(client.get("/soukromi/").content.decode())
    assert "tlačítkem Smazat účet. Smaže se to hned." in page

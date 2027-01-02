import re
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.main import app
from app.models import Follow, Like, Post, Project, User

client = TestClient(app)

def test_home_pade_loads():
    response = client.get("/")
    assert response.status_code == 200

def test_old_projects_url_redirects_to_explore():
    response = client.get("/projects", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/explore"


def test_blog_api_returns_json_list():
    response = client.get("/api/blog")
    assert response.status_code == 200
    assert isinstance(response.json(), list)


def _unique_username():
    """Generates a fresh username per test so runs don't collide on uniqueness."""
    return f"testuser_{uuid.uuid4().hex[:8]}"


def test_register_page_loads():
    response = client.get("/register")
    assert response.status_code == 200


def test_register_success_redirects_home():
    username = _unique_username()
    response = client.post(
        "/register",
        data={
            "username": username,
            "password": "correct-password",
            "confirm_password": "correct-password",
            "biography": "Test bio",
        },
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/"


def test_register_password_mismatch_shows_error():
    response = client.post(
        "/register",
        data={
            "username": _unique_username(),
            "password": "correct-password",
            "confirm_password": "different-password",
        },
    )
    assert response.status_code == 400
    assert "Passwords do not match" in response.text

def test_register_duplicate_username_shows_error():
    payload = {
        "username": _unique_username(),
        "password": "correct-password",
        "confirm_password": "correct-password",
    }
    first = client.post("/register", data=payload, follow_redirects=False)
    assert first.status_code == 303

    second = client.post("/register", data=payload, follow_redirects=False)
    assert second.status_code == 400
    assert "already taken" in second.text


def test_login_page_loads():
    response = client.get("/login")
    assert response.status_code == 200


def test_login_success_redirects_home():
    username = _unique_username()
    password = "correct-password"
    client.post(
        "/register",
        data={"username": username, "password": password, "confirm_password": password},
        follow_redirects=False,
    )

    response = client.post(
        "/login",
        data={"username": username, "password": password},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/"


def test_login_wrong_password_shows_error():
    username = _unique_username()
    password = "correct-password"
    client.post(
        "/register",
        data={"username": username, "password": password, "confirm_password": password},
        follow_redirects=False,
    )

    response = client.post(
        "/login",
        data={"username": username, "password": "wrong-password"},
    )
    assert response.status_code == 401
    assert "Invalid username or password" in response.text

'''

'''

def _register(test_client, username, password="correct-password", biography=""):
    """Registers a user through the real /register route; leaves test_client logged in as them."""
    return test_client.post(
        "/register",
        data={
            "username": username,
            "password": password,
            "confirm_password": password,
            "biography": biography,
        },
        follow_redirects=False,
    )


def test_navbar_has_profile_link():
    response = client.get("/")
    assert 'href="/profile"' in response.text


def test_profile_redirects_to_login_when_logged_out():
    fresh_client = TestClient(app)  # no session cookie
    response = fresh_client.get("/profile", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"


def test_profile_redirects_to_own_page_when_logged_in():
    fresh_client = TestClient(app)
    username = _unique_username()
    _register(fresh_client, username)

    response = fresh_client.get("/profile", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == f"/profile/{username}"


def test_profile_page_shows_username_and_bio():
    username = _unique_username()
    _register(TestClient(app), username, biography="Test bio for the profile page")

    response = client.get(f"/profile/{username}")
    assert response.status_code == 200
    assert username in response.text
    assert "Test bio for the profile page" in response.text


def test_profile_page_without_bio_shows_placeholder():
    username = _unique_username()
    _register(TestClient(app), username)

    response = client.get(f"/profile/{username}")
    assert response.status_code == 200
    assert "No bio yet." in response.text


def test_profile_unknown_user_returns_404():
    response = client.get(f"/profile/{_unique_username()}")
    assert response.status_code == 404


def _new_user():
    """Registers a fresh user; returns (logged-in client, username)."""
    user_client = TestClient(app)
    username = _unique_username()
    _register(user_client, username)
    return user_client, username


def test_follow_increases_follower_count():
    _, target_name = _new_user()
    follower, _ = _new_user()

    response = follower.post(f"/profile/{target_name}/follow", follow_redirects=False)
    assert response.status_code == 303

    page = follower.get(f"/profile/{target_name}").text
    assert "1 followers" in page
    assert "Following" in page


def test_navbar_logged_out_shows_sign_in():
    text = TestClient(app).get("/").text
    assert 'href="/login"' in text
    assert 'action="/logout"' not in text


def test_navbar_logged_in_shows_account_menu():
    user_client, _ = _new_user()
    text = user_client.get("/").text
    assert 'action="/logout"' in text
    assert 'href="/profile"' in text


def test_logout_clears_session():
    user_client, _ = _new_user()
    response = user_client.post("/logout", follow_redirects=False)
    assert response.status_code == 303
    after = user_client.get("/profile", follow_redirects=False)
    assert after.headers["location"] == "/login"

'''
Username searching
'''

def test_search_finds_user_by_part_of_name():
    _, username = _new_user()
    response = client.get(f"/search?q={username[-6:]}")
    assert response.status_code == 200
    assert f'href="/profile/{username}"' in response.text


def test_search_with_no_match():
    response = client.get("/search?q=nobody_has_this_name_xyz")
    assert "No accounts match" in response.text


def test_search_empty_query_shows_prompt():
    assert "Type a username" in client.get("/search").text

def test_navbar_has_no_chatbot_link():
    response = client.get("/")
    assert 'AI Chat bot' not in response.text

#Post create
def test_create_post_requires_login():
    logged_out = TestClient(app)     # fresh browser, no cookie
    response = logged_out.post(
        "/api/blog",
        json={"title": "Test", "content": "Test content"},
    )
    assert response.status_code == 401

def test_create_post_uses_logged_in_username():
    user_client, username = _new_user()                 # logged-in browser + its username
    title = f"Post by {_unique_username()}"                     # unique, so we find exactly this post

    response = user_client.post(
        "/api/blog",
        json={"title": title, "content": "Test content"},
    )
    assert response.status_code == 201

    page = user_client.get("/blog").text
    assert title in page
    assert username in page


def _write_post(user_client, content="Test content"):
    """Publishes a post through the form; returns (url, title)."""
    title = f"Post {uuid.uuid4().hex}"
    response = user_client.post(
        "/blog/new", data={"title": title, "content": content}, follow_redirects=False
    )
    assert response.status_code == 303
    return response.headers["location"], title


def test_write_page_requires_login():
    logged_out = TestClient(app)
    for response in (
        logged_out.get("/blog/new", follow_redirects=False),
        logged_out.post("/blog/new", data={"title": "a", "content": "b"}, follow_redirects=False),
    ):
        assert response.status_code == 303
        assert response.headers["location"] == "/login"


def test_write_post_shows_on_its_page():
    user_client, _ = _new_user()
    assert user_client.get("/blog/new").status_code == 200
    url, title = _write_post(user_client, "first line\nsecond line")
    page = user_client.get(url).text
    assert title in page
    assert "first line\nsecond line" in page


def test_invalid_post_keeps_what_was_typed():
    user_client, _ = _new_user()
    blank = user_client.post("/blog/new", data={"title": "   ", "content": "my draft"})
    assert blank.status_code == 400
    assert "my draft" in blank.text
    too_long = user_client.post("/blog/new", data={"title": "x" * 101, "content": "my draft"})
    assert too_long.status_code == 400
    assert "at most 100" in too_long.text


def test_post_content_is_escaped():
    user_client, _ = _new_user()
    url, _ = _write_post(user_client, "<script>alert(1)</script>")
    for path in (url, f"{url}/edit"):
        assert "<script>alert(1)</script>" not in user_client.get(path).text


def test_author_can_edit_post():
    user_client, _ = _new_user()
    url, title = _write_post(user_client)
    assert title in user_client.get(f"{url}/edit").text

    response = user_client.post(f"{url}/edit", data={"title": title, "content": "Rewritten"})
    assert response.status_code == 200
    assert "Rewritten" in response.text


def test_author_can_delete_post():
    user_client, _ = _new_user()
    url, title = _write_post(user_client)
    response = user_client.post(f"{url}/delete")
    assert response.status_code == 200
    assert title not in response.text
    assert user_client.get(url).status_code == 404


def test_delete_post_that_has_likes():
    user_client, username = _new_user()
    url, _ = _write_post(user_client)
    with SessionLocal() as db:
        user = db.query(User).filter(User.username == username).one()
        db.add(Like(user_id=user.id, post_id=int(url.rsplit("/", 1)[1])))
        db.commit()
    user_client.post(f"{url}/delete")
    assert user_client.get(url).status_code == 404


def test_others_cannot_edit_or_delete_post():
    author, _ = _new_user()
    url, title = _write_post(author)
    other, _ = _new_user()

    assert f"{url}/delete" in author.get(url).text
    assert f"{url}/delete" not in other.get(url).text
    assert other.get(f"{url}/edit").status_code == 403
    assert other.post(f"{url}/edit", data={"title": "hacked", "content": "x"}).status_code == 403
    assert other.post(f"{url}/delete").status_code == 403

    logged_out = TestClient(app)
    for action in ("edit", "delete"):
        response = logged_out.post(f"{url}/{action}", follow_redirects=False)
        assert response.headers["location"] == "/login"
    assert title in author.get(url).text


def test_old_devlog_url_redirects_to_explore():
    response = client.get("/blog", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/explore"


def test_following_tab_only_shows_followed_people():
    followed, followed_name = _new_user()
    stranger, _ = _new_user()
    _, followed_title = _write_post(followed)
    _, stranger_title = _write_post(stranger)
    reader, _ = _new_user()
    reader.post(f"/profile/{followed_name}/follow")

    latest = reader.get("/explore").text
    assert followed_title in latest and stranger_title in latest
    following = reader.get("/explore?tab=following").text
    assert followed_title in following
    assert stranger_title not in following


def test_following_tab_requires_login():
    response = TestClient(app).get("/explore?tab=following", follow_redirects=False)
    assert response.headers["location"] == "/login"


def test_explore_splits_posts_into_pages():
    author, author_name = _new_user()
    titles = [_write_post(author)[1] for _ in range(21)]
    reader, _ = _new_user()
    reader.post(f"/profile/{author_name}/follow")

    first = reader.get("/explore?tab=following").text
    second = reader.get("/explore?tab=following&page=2").text
    assert titles[-1] in first and titles[0] not in first
    assert titles[0] in second and titles[-1] not in second


def test_search_finds_posts():
    user_client, _ = _new_user()
    word = uuid.uuid4().hex
    _, title = _write_post(user_client, f"something about {word}")
    assert title in client.get(f"/search?q={word}").text


def _post_id(url):
    return int(url.rsplit("/", 1)[1])


def _update_post(url, **fields):
    """Sets columns the site has no form for yet, such as visibility."""
    with SessionLocal() as db:
        db.query(Post).filter(Post.id == _post_id(url)).update(fields)
        db.commit()


@pytest.mark.parametrize("data", [
    {"title": "A title", "content": ""},
    {"title": "A title", "content": "  \n "},
    {"title": "", "content": "Some content"},
    {},
])
def test_post_needs_title_and_content(data):
    user_client, _ = _new_user()
    response = user_client.post("/blog/new", data=data)
    assert response.status_code == 400
    assert "needs a title and some content" in response.text


def test_title_of_exactly_100_characters_is_allowed():
    user_client, _ = _new_user()
    title = uuid.uuid4().hex.ljust(100, "x")
    response = user_client.post("/blog/new", data={"title": title, "content": "x"})
    assert response.status_code == 200
    assert title in response.text


def test_post_title_is_escaped():
    user_client, username = _new_user()
    word = uuid.uuid4().hex
    title = f'"><script>{word}</script>'
    response = user_client.post("/blog/new", data={"title": title, "content": "x"}, follow_redirects=False)
    url = response.headers["location"]
    for path in (url, f"{url}/edit", "/explore", f"/search?q={word}", f"/profile/{username}"):
        page = user_client.get(path).text
        assert word in page
        assert f"<script>{word}" not in page


def test_edit_can_change_title():
    user_client, _ = _new_user()
    url, old_title = _write_post(user_client)
    new_title = f"Renamed {uuid.uuid4().hex}"
    page = user_client.post(f"{url}/edit", data={"title": new_title, "content": "x"}).text
    assert new_title in page
    assert old_title not in page


def test_invalid_edit_keeps_draft_and_leaves_post_unchanged():
    user_client, _ = _new_user()
    url, title = _write_post(user_client, "original content")
    response = user_client.post(f"{url}/edit", data={"title": "", "content": "my new draft"})
    assert response.status_code == 400
    assert "my new draft" in response.text
    assert f'action="{url}/edit"' in response.text

    page = user_client.get(url).text
    assert title in page
    assert "original content" in page


def test_edit_and_delete_missing_post_return_404():
    user_client, _ = _new_user()
    url, _ = _write_post(user_client)
    user_client.post(f"{url}/delete")
    assert user_client.get(f"{url}/edit").status_code == 404
    assert user_client.post(f"{url}/edit", data={"title": "a", "content": "b"}).status_code == 404
    assert user_client.post(f"{url}/delete").status_code == 404


def test_deleting_one_post_keeps_the_others():
    user_client, username = _new_user()
    deleted_url, _ = _write_post(user_client)
    kept_url, _ = _write_post(user_client)
    with SessionLocal() as db:
        user_id = db.query(User).filter(User.username == username).one().id
        db.add(Like(user_id=user_id, post_id=_post_id(kept_url)))
        db.commit()

    user_client.post(f"{deleted_url}/delete")

    assert user_client.get(kept_url).status_code == 200
    with SessionLocal() as db:
        assert db.get(Like, (user_id, _post_id(kept_url))) is not None


@pytest.mark.parametrize("hidden", [
    {"published": False},
    {"visibility": "followers"},
    {"visibility": "close_friends"},
])
def test_hidden_posts_do_not_leak(hidden):
    author, author_name = _new_user()
    url, title = _write_post(author)
    _update_post(url, **hidden)
    reader, _ = _new_user()
    reader.post(f"/profile/{author_name}/follow")

    assert reader.get(url).status_code == 404
    for path in ("/explore", "/explore?tab=following", f"/profile/{author_name}"):
        assert title not in reader.get(path).text
    # The search box repeats the query, so look for the link instead of the title.
    assert f'{url}"' not in reader.get("/search", params={"q": title}).text


def test_following_tab_ignores_pending_follows():
    author, author_name = _new_user()
    _, title = _write_post(author)
    reader, reader_name = _new_user()
    with SessionLocal() as db:
        ids = {name: db.query(User).filter(User.username == name).one().id for name in (author_name, reader_name)}
        db.add(Follow(follower_id=ids[reader_name], followed_id=ids[author_name], status="pending"))
        db.commit()
    assert title not in reader.get("/explore?tab=following").text


def test_unfollowing_removes_posts_from_following_tab():
    author, author_name = _new_user()
    _, title = _write_post(author)
    reader, _ = _new_user()
    reader.post(f"/profile/{author_name}/follow")
    assert title in reader.get("/explore?tab=following").text
    reader.post(f"/profile/{author_name}/follow")
    assert title not in reader.get("/explore?tab=following").text


def test_empty_following_tab_shows_hint():
    user_client, _ = _new_user()
    assert "Nothing here yet" in user_client.get("/explore?tab=following").text


def test_explore_works_logged_out_and_shows_newest_first():
    author, _ = _new_user()
    _, older = _write_post(author)
    _, newer = _write_post(author)
    page = TestClient(app).get("/explore").text
    assert page.index(newer) < page.index(older)


def test_explore_page_links():
    author, author_name = _new_user()
    for _ in range(20):
        _write_post(author)
    reader, _ = _new_user()
    reader.post(f"/profile/{author_name}/follow")

    # Exactly one full page, so there is nothing older to link to.
    assert ">Older<" not in reader.get("/explore?tab=following").text

    _write_post(author)
    first = reader.get("/explore?tab=following").text
    assert "tab=following&amp;page=2" in first and ">Newer<" not in first
    second = reader.get("/explore?tab=following&page=2").text
    assert "tab=following&amp;page=1" in second and ">Older<" not in second
    assert "No more posts" in reader.get("/explore?tab=following&page=3").text


@pytest.mark.parametrize("query", ["page=0", "page=-1", "page=abc", "page=10001", "tab=nonsense"])
def test_explore_rejects_bad_parameters(query):
    assert client.get(f"/explore?{query}").status_code == 422


def test_search_matches_post_title_in_any_case():
    user_client, _ = _new_user()
    url, title = _write_post(user_client)
    assert f'{url}"' in client.get("/search", params={"q": title.upper()}).text


def test_search_treats_wildcards_as_plain_text():
    user_client, _ = _new_user()
    word = uuid.uuid4().hex
    plain_url, _ = _write_post(user_client, f"{word} 100 done")
    percent_url, _ = _write_post(user_client, f"{word} 100% done")
    page = client.get("/search", params={"q": f"{word} 100%"}).text
    assert f'{percent_url}"' in page
    assert f'{plain_url}"' not in page


def test_search_with_no_matching_posts():
    assert "No posts match" in client.get(f"/search?q={uuid.uuid4().hex}").text


def test_long_post_is_shortened_in_lists_but_not_on_its_page():
    user_client, _ = _new_user()
    word = uuid.uuid4().hex
    url, _ = _write_post(user_client, f"{word} " + "filler " * 60 + "THE-END")
    assert "THE-END" not in client.get(f"/search?q={word}").text
    assert "THE-END" in client.get(url).text


# raise_server_exceptions=False returns a crash as a 500 instead of raising it here.
def test_huge_post_id_does_not_crash():
    user_client, _ = _new_user()
    browser = TestClient(app, raise_server_exceptions=False, cookies=user_client.cookies)
    huge = 2**31  # one more than a Postgres integer can hold
    assert browser.get(f"/blog/{huge}").status_code < 500
    assert browser.get(f"/blog/{huge}/edit").status_code < 500
    assert browser.post(f"/blog/{huge}/delete").status_code < 500


def test_null_characters_are_removed():
    user_client, _ = _new_user()
    assert user_client.get("/search?q=%00").status_code == 200

    url, _ = _write_post(user_client, "b\x00c")
    assert "bc" in user_client.get(url).text
    edited = user_client.post(f"{url}/edit", data={"title": "a\x00b", "content": "d\x00e"})
    assert edited.status_code == 200
    assert "de" in edited.text

    created = user_client.post("/api/blog", json={"title": "a\x00b", "content": "b\x00c"})
    assert created.status_code == 201
    assert created.json()["title"] == "ab"
    assert user_client.post("/api/blog", json={"title": "\x00", "content": "x"}).status_code == 422


# Tech projects
def _add_project(user_client, username, description="Test description"):
    """Adds a project through the form; returns (url, name)."""
    name = f"Project {uuid.uuid4().hex}"
    response = user_client.post(
        "/projects/new", data={"name": name, "description": description}, follow_redirects=False
    )
    assert response.status_code == 303
    assert response.headers["location"] == f"/profile/{username}/projects"
    with SessionLocal() as db:
        return f"/projects/{db.query(Project).filter(Project.name == name).one().id}", name


def test_navbar_has_no_projects_link():
    user_client, _ = _new_user()
    assert "Tech Projects" not in user_client.get("/").text


def test_projects_show_only_on_their_owners_profile():
    owner, owner_name = _new_user()
    _, name = _add_project(owner, owner_name)
    _, other_name = _new_user()

    visitor = TestClient(app)
    assert f'href="/profile/{owner_name}/projects"' in visitor.get(f"/profile/{owner_name}").text
    assert name in visitor.get(f"/profile/{owner_name}/projects").text
    other_page = visitor.get(f"/profile/{other_name}/projects").text
    assert name not in other_page
    assert "No tech projects yet" in other_page


def test_projects_of_unknown_user_return_404():
    assert client.get(f"/profile/{_unique_username()}/projects").status_code == 404


def test_owner_can_edit_and_delete_project():
    owner, owner_name = _new_user()
    url, name = _add_project(owner, owner_name)
    assert name in owner.get(f"{url}/edit").text

    page = owner.post(f"{url}/edit", data={"name": "Renamed", "description": "New text"}).text
    assert "Renamed" in page and "New text" in page and name not in page
    assert "Renamed" not in owner.post(f"{url}/delete").text
    assert owner.get(f"{url}/edit").status_code == 404


def test_only_the_owner_can_change_a_project():
    owner, owner_name = _new_user()
    url, name = _add_project(owner, owner_name)
    projects_page = f"/profile/{owner_name}/projects"
    other, _ = _new_user()
    logged_out = TestClient(app)

    assert f"{url}/delete" in owner.get(projects_page).text
    for browser in (other, logged_out):
        page = browser.get(projects_page).text
        assert f"{url}/delete" not in page and f"{url}/edit" not in page
        assert "/projects/new" not in page

    assert other.get(f"{url}/edit").status_code == 403
    assert other.post(f"{url}/edit", data={"name": "hacked"}).status_code == 403
    assert other.post(f"{url}/delete").status_code == 403
    for response in (
        logged_out.get("/projects/new", follow_redirects=False),
        logged_out.post("/projects/new", data={"name": "a"}, follow_redirects=False),
        logged_out.get(f"{url}/edit", follow_redirects=False),
        logged_out.post(f"{url}/edit", data={"name": "a"}, follow_redirects=False),
        logged_out.post(f"{url}/delete", follow_redirects=False),
    ):
        assert response.headers["location"] == "/login"
    assert name in owner.get(projects_page).text


@pytest.mark.parametrize("name, message", [("  ", "needs a name"), ("x" * 101, "at most 100")])
def test_invalid_project_keeps_what_was_typed(name, message):
    owner, owner_name = _new_user()
    url, old_name = _add_project(owner, owner_name)
    for path in ("/projects/new", f"{url}/edit"):
        response = owner.post(path, data={"name": name, "description": "my draft"})
        assert response.status_code == 400
        assert message in response.text and "my draft" in response.text
    assert old_name in owner.get(f"/profile/{owner_name}/projects").text


def test_two_people_can_use_the_same_project_name():
    for _ in range(2):
        user_client, _ = _new_user()
        for name in ("Same name", "\u65e5\u672c\u8a9e"):
            assert user_client.post("/projects/new", data={"name": name}).status_code == 200


def test_project_description_links_are_safe():
    owner, owner_name = _new_user()
    _add_project(owner, owner_name, "https://example.com/repo <script>alert(1)</script> javascript:alert(1)")
    page = owner.get(f"/profile/{owner_name}/projects").text
    assert 'href="https://example.com/repo"' in page
    assert "<script>alert(1)" not in page
    assert 'href="javascript:' not in page


def test_deleting_a_project_keeps_its_posts():
    owner, owner_name = _new_user()
    project_url, _ = _add_project(owner, owner_name)
    post_url, _ = _write_post(owner)
    _update_post(post_url, project_id=int(project_url.rsplit("/", 1)[1]))
    assert owner.post(f"{project_url}/delete").status_code == 200
    assert owner.get(post_url).status_code == 200


def test_explore_people_lists_accounts_in_pages():
    # Names starting with "!" sort first, so these accounts fill the first page.
    names = sorted(f"!{i:02}_{uuid.uuid4().hex[:8]}" for i in range(21))
    with SessionLocal() as db:
        db.add_all([User(username=name, hashed_password="x", biography=f"Bio of {name}") for name in names])
        db.commit()

    visitor = TestClient(app)
    pages = [visitor.get(f"/explore?tab=people&page={number}").text for number in (1, 2)]
    for name in names:
        assert sum(f'href="/profile/{name}"' in page for page in pages) == 1
    assert f"Bio of {names[0]}" in "".join(pages)
    assert ">Next<" in pages[0] and ">Previous<" not in pages[0]
    assert ">Previous<" in pages[1]
    assert "No more people" in visitor.get("/explore?tab=people&page=10000").text


def test_explore_projects_lists_newest_first_in_pages():
    owner, owner_name = _new_user()
    names = [_add_project(owner, owner_name, f"About {number}")[1] for number in range(21)]

    visitor = TestClient(app)
    first, second = [visitor.get(f"/explore?tab=projects&page={number}").text for number in (1, 2)]
    assert first.index(names[20]) < first.index(names[1])
    assert names[0] not in first and names[0] in second
    assert f'href="/profile/{owner_name}/projects"' in first and "About 20" in first
    assert ">Older<" in first and ">Newer<" in second
    assert "No more projects" in visitor.get("/explore?tab=projects&page=10000").text


def test_bio_can_be_changed_and_removed():
    user, username = _new_user()
    response = user.post(
        "/settings/profile", data={"biography": "  Learning\r\nFastAPI <b>\x00 "}, follow_redirects=False
    )
    assert response.status_code == 303
    assert response.headers["location"] == f"/profile/{username}"
    assert "Learning FastAPI &lt;b&gt;" in client.get(f"/profile/{username}").text
    assert "Learning FastAPI &lt;b&gt;" in user.get("/settings/profile").text

    user.post("/settings/profile", data={"biography": "   "})
    assert "No bio yet." in client.get(f"/profile/{username}").text


def test_bio_that_is_too_long_is_rejected():
    user, username = _new_user()
    assert user.post("/settings/profile", data={"biography": "a" * 300}, follow_redirects=False).status_code == 303
    response = user.post("/settings/profile", data={"biography": "b" * 301})
    assert response.status_code == 400
    assert "at most 300" in response.text and "b" * 301 in response.text
    assert "a" * 300 in client.get(f"/profile/{username}").text


def test_editing_a_profile_requires_login():
    visitor = TestClient(app)
    for response in (
        visitor.get("/settings/profile", follow_redirects=False),
        visitor.post("/settings/profile", data={"biography": "Hi"}, follow_redirects=False),
    ):
        assert response.status_code == 303
        assert response.headers["location"] == "/login"


def test_sign_up_rejects_an_email_as_username():
    visitor = TestClient(app)
    email = f"{_unique_username()}@example.com"
    response = _register(visitor, email)
    assert response.status_code == 400
    assert "Usernames can&#39;t contain @" in response.text
    assert client.get(f"/profile/{email}").status_code == 404


def test_username_can_be_changed():
    user, old_name = _new_user()
    post_url, _ = _write_post(user)
    new_name = _unique_username()

    response = user.post(
        "/settings/profile", data={"username": f" {new_name}\x00 ", "biography": "Hi"}, follow_redirects=False
    )
    assert response.status_code == 303
    assert response.headers["location"] == f"/profile/{new_name}"
    assert client.get(f"/profile/{old_name}").status_code == 404
    assert new_name in client.get(post_url).text
    assert user.get("/settings/profile", follow_redirects=False).status_code == 200  # still logged in

    for name, expected in ((new_name, 303), (old_name, 401)):
        login = TestClient(app).post(
            "/login", data={"username": name, "password": "correct-password"}, follow_redirects=False
        )
        assert login.status_code == expected


def test_username_cannot_be_changed_to_an_email_or_a_taken_name():
    user, username = _new_user()
    _, taken = _new_user()
    for name, message in (
        ("me@example.com", "Usernames can&#39;t contain @"),
        (taken, "Username already taken"),
        (taken.upper(), "Username already taken"),
    ):
        response = user.post("/settings/profile", data={"username": name, "biography": "My draft"})
        assert response.status_code == 400
        assert message in response.text
        assert name in response.text and "My draft" in response.text
    assert "No bio yet." in client.get(f"/profile/{username}").text


def test_username_capitals_can_be_changed():
    user, username = _new_user()
    user.post("/settings/profile", data={"username": username.upper()})
    assert client.get(f"/profile/{username.upper()}").status_code == 200


def test_account_with_an_email_username_can_edit_its_bio_and_rename():
    user, username = _new_user()
    email = f"{username}@example.com"
    with SessionLocal() as db:  # made before sign-up rejected emails
        db.query(User).filter(User.username == username).update({"username": email})
        db.commit()

    assert user.post("/settings/profile", data={"username": email, "biography": "Hi"}, follow_redirects=False).status_code == 303
    assert user.post("/settings/profile", data={"username": username}, follow_redirects=False).status_code == 303
    assert client.get(f"/profile/{email}").status_code == 404
    assert client.get(f"/profile/{username}").status_code == 200


def test_only_the_owner_sees_the_edit_link():
    owner, username = _new_user()
    other, _ = _new_user()
    assert "Add a bio" in owner.get(f"/profile/{username}").text
    for visitor in (other, TestClient(app)):
        assert "Add a bio" not in visitor.get(f"/profile/{username}").text


'''
Home page
'''

@pytest.fixture(scope="module")
def site_owner():
    """The account the home page shows projects for; returns (logged-in client, username)."""
    owner = TestClient(app)
    username = "Atalky"  # capital A, like the live account
    assert _register(owner, username).status_code == 303
    return owner, username


def _add_named_project(user_client, name, description="Test description"):
    response = user_client.post(
        "/projects/new", data={"name": name, "description": description}, follow_redirects=False
    )
    assert response.status_code == 303


def test_home_introduces_atal_before_the_posts():
    author, _ = _new_user()
    _write_post(author)
    text = TestClient(app).get("/").text
    assert 'href="https://github.com/Atalky"' in text
    assert 'href="https://www.linkedin.com/in/atal-yousafzai"' in text
    assert text.index("I'm Atal") < text.index("Latest posts")


def test_home_gives_visitors_a_reason_to_join():
    text = TestClient(app).get("/").text
    assert "See what your friends are building" in text
    assert "Create an account" in text

    user_client, _ = _new_user()
    text = user_client.get("/").text
    assert "Create an account" not in text
    assert 'href="/explore?tab=following"' in text


def test_home_lists_the_owners_projects_with_the_top_one_first(site_owner):
    owner, username = site_owner
    newer = f"Project {uuid.uuid4().hex}"
    _add_named_project(owner, "Bugs & Buds")
    _add_named_project(owner, newer, description="Short summary\nLonger details")

    text = TestClient(app).get("/").text
    projects = text[text.index("My projects"):]
    assert projects.index("Bugs &amp; Buds") < projects.index(newer)
    assert f'href="/profile/{username}/projects"' in projects
    assert "Short summary" in projects and "Longer details" not in projects


def test_home_leaves_out_other_peoples_projects(site_owner):
    other, username = _new_user()
    _, other_project = _add_project(other, username)

    # Same name in different capitals, signed up later.
    copycat = TestClient(app)
    _register(copycat, "ATALKY")
    copycat_project = f"Project {uuid.uuid4().hex}"
    _add_named_project(copycat, copycat_project)

    text = client.get("/").text
    assert other_project not in text
    assert copycat_project not in text
    assert 'href="/profile/ATALKY"' not in text


def test_pictures_and_stylesheets_load():
    """A mistyped file name wouldn't break a page, it would just leave a blank gap in the picture."""
    page = client.get("/").text
    stylesheets = re.findall(r'href="[^"]*(/static/css/[^"?]+)', page)
    assert {"/static/css/style.css", "/static/css/scenes.css", "/static/css/home.css"} <= set(stylesheets)

    for address in stylesheets:
        response = client.get(address)
        assert response.status_code == 200
        for picture in re.findall(r'url\("\.\./img/([^"]+)"\)', response.text):
            assert client.get(f"/static/img/{picture}").status_code == 200, picture


def test_each_page_has_its_own_world():
    author, username = _new_user()
    post_url, _ = _write_post(author)
    visitor = TestClient(app)
    for address, world, scene in [
        ("/", "home", "scene-sky"),
        ("/explore", "earth", "scene-woods"),
        ("/search?q=test", "earth", "scene-woods"),
        (post_url, "earth", "scene-woods"),
        (f"/profile/{username}", "moon", "scene-moonbase"),
        (f"/profile/{username}/projects", "moon", "scene-moonbase"),
        ("/login", "space", "scene-drift"),
        ("/register", "space", "scene-drift"),
        ("/no-such-page", "space", "scene-drift"),
    ]:
        page = visitor.get(address).text
        assert f'world-{world}"' in page, address
        assert scene in page, address

    # Nothing moves while people write.
    assert 'class="scene' not in author.get("/blog/new").text


def test_pictures_hold_no_scripts():
    """SVG files can contain code, so check that ours are only shapes."""
    for picture in Path("app/static/img").glob("*.svg"):
        text = picture.read_text(encoding="utf-8").lower()
        assert "<script" not in text and "javascript:" not in text and not re.search(r"\son\w+=", text), picture.name

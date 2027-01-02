import re
import secrets
from typing import Literal

from fastapi import FastAPI, Request, status, HTTPException, Depends, Form, Query
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pathlib import Path
from datetime import date
from schemas import BlogCreate, BlogResponse

from .database import Base, engine, get_db
from .models import Follow, Like, Post, Project, User
from .auth import hash_password, verify_password

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

# Password hashing helpers are defined in app/auth.py.

BASE_DIR = Path(__file__).resolve().parent   # always point to /Website/app, wherever you run from
app = FastAPI()
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")
# Goes in the stylesheet's address, so browsers fetch it again after a change instead of using an old copy.
templates.env.globals["style_version"] = lambda name: int((BASE_DIR / "static/css" / name).stat().st_mtime)

'''
Cookies - middleware 
'''
from starlette.middleware.sessions import SessionMiddleware
import os

app.add_middleware(SessionMiddleware, secret_key=os.environ["SECRET_KEY"])
'''
database
'''
Base.metadata.create_all(bind=engine)

'''
Index
'''
SITE_OWNER = "atalky"        # whose projects the home page shows, in any mix of capitals
TOP_PROJECT = "Bugs & Buds"  # listed first on the home page
HOME_PROJECTS = 5


def get_site_owner(db: Session) -> User | None:
    # Usernames are case-sensitive, so someone else could sign up as "ATALKY". The oldest account is the real one.
    return db.query(User).filter(func.lower(User.username) == SITE_OWNER).order_by(User.id).first()


@app.get("/", include_in_schema=False)
def home(request: Request, db: Session = Depends(get_db)):
    owner = get_site_owner(db)
    projects = []
    if owner:
        projects = (
            db.query(Project)
            .filter(Project.owner_id == owner.id)
            # False sorts before True, so the top project comes first and the rest are newest first.
            .order_by(Project.name != TOP_PROJECT, Project.created_at.desc(), Project.id.desc())
            .limit(HOME_PROJECTS)
            .all()
        )

    recent_posts = (
        db.query(Post)
        .options(joinedload(Post.author))
        .filter(Post.published == True, Post.visibility == "public")
        .order_by(Post.date_posted.desc(), Post.id.desc())
        .limit(3)
        .all()
    )
    return templates.TemplateResponse(
        request, "index.html",
        {"owner": owner, "projects": projects, "recent_posts": recent_posts},
    )

'''
GET /login - renders the login form.
'''
@app.get("/login", include_in_schema=False)
def login_page(request: Request):
    return templates.TemplateResponse(request, "login.html", {})

'''
GET /register - renders the signup form.
'''
@app.get("/register", include_in_schema=False)
def register_page(request: Request):
    return templates.TemplateResponse(request, "register.html", {})

'''
profile pages
'''
@app.get("/profile", include_in_schema=False)
def my_profile(request: Request, db: Session = Depends(get_db)):
    user_id = request.session.get("user_id")
    if not user_id:
        return RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        return RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)

    return RedirectResponse(url=f"/profile/{user.username}", status_code=status.HTTP_303_SEE_OTHER)


def profile_context(request: Request, username: str, db: Session) -> dict:
    """Data for the top of a profile, shared by its posts and projects tabs. Raises 404 for unknown users."""
    user = db.query(User).filter(User.username == username).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    viewer = current_user(request, db)
    return {
        "title": user.username,
        "profile_user": user,
        "viewer": viewer,
        "is_following": viewer is not None and db.get(Follow, (viewer.id, user.id)) is not None,
        "follower_count": db.query(Follow).filter(Follow.followed_id == user.id, Follow.status == "accepted").count(),
        "following_count": db.query(Follow).filter(Follow.follower_id == user.id, Follow.status == "accepted").count(),
    }


@app.get("/profile/{username}", include_in_schema=False)
def profile_page(request: Request, username: str, db: Session = Depends(get_db)):
    context = profile_context(request, username, db)
    user_posts = (
        db.query(Post)
        .filter(Post.author_id == context["profile_user"].id, Post.published == True, Post.visibility == "public")
        .order_by(Post.date_posted.desc())
        .all()
    )
    return templates.TemplateResponse(request, "profile.html", {**context, "tab": "posts", "posts": user_posts})


@app.get("/profile/{username}/projects", include_in_schema=False)
def profile_projects(request: Request, username: str, db: Session = Depends(get_db)):
    context = profile_context(request, username, db)
    projects = (
        db.query(Project)
        .filter(Project.owner_id == context["profile_user"].id)
        .order_by(Project.created_at.desc(), Project.id.desc())
        .all()
    )
    return templates.TemplateResponse(
        request, "profile_projects.html", {**context, "tab": "projects", "projects": projects}
    )


BIO_MAX_LENGTH = 300


def username_error(username: str) -> str | None:
    """Return what is wrong with the username, or None if it is fine."""
    if "@" in username:
        return "Usernames can't contain @. Everyone can see them, so please don't use your email address."
    return None


def profile_form(request: Request, viewer: User, username: str, biography: str, error: str | None = None):
    return templates.TemplateResponse(
        request, "profile_form.html",
        {
            "title": "Edit profile",
            "viewer": viewer,
            "username": username,
            "biography": biography,
            "bio_max_length": BIO_MAX_LENGTH,
            "error": error,
        },
        status_code=status.HTTP_400_BAD_REQUEST if error else status.HTTP_200_OK,
    )


# Not under /profile/, where it would hide the profile of a user with the same name as the page.
@app.get("/settings/profile", include_in_schema=False)
def edit_profile_page(request: Request, db: Session = Depends(get_db)):
    viewer = current_user(request, db)
    if viewer is None:
        return redirect_to("/login")
    return profile_form(request, viewer, viewer.username, viewer.biography or "")


@app.post("/settings/profile", include_in_schema=False)
def edit_profile(
    request: Request,
    username: str = Form(""),
    biography: str = Form(""),
    db: Session = Depends(get_db),
):
    viewer = current_user(request, db)
    if viewer is None:
        return redirect_to("/login")

    username = clean_text(username) or viewer.username
    # Profiles show the bio as one paragraph, so line breaks become spaces.
    biography = " ".join(clean_text(biography).split())
    if len(biography) > BIO_MAX_LENGTH:
        return profile_form(
            request, viewer, username, biography, error=f"Bios can be at most {BIO_MAX_LENGTH} characters."
        )

    # Only checked when it changes, so accounts with an older name can still edit their bio.
    if username != viewer.username:
        error = username_error(username)
        # Capitals are ignored because the home page finds its owner that way (see get_site_owner).
        taken = db.query(User).filter(func.lower(User.username) == func.lower(username), User.id != viewer.id).first()
        if error is None and taken:
            error = "Username already taken"
        if error:
            return profile_form(request, viewer, username, biography, error=error)

    viewer.username = username
    viewer.biography = biography or None
    db.commit()
    return redirect_to(f"/profile/{viewer.username}")


'''devlog pages'''

POSTS_PER_PAGE = 20
PEOPLE_PER_PAGE = 20
PROJECTS_PER_PAGE = 20
TITLE_MAX_LENGTH = 100  # matches BlogBase in schemas.py


@app.get("/explore", include_in_schema=False)
def explore(
    request: Request,
    tab: Literal["latest", "following", "projects", "people"] = "latest",
    page: int = Query(1, ge=1, le=10000),
    db: Session = Depends(get_db),
):
    """Posts from everyone ("latest") or followed people ("following"), all projects, or all accounts ("people")."""
    viewer = current_user(request, db)
    if tab == "following" and viewer is None:
        return redirect_to("/login")

    if tab == "projects":
        projects = (
            db.query(Project)
            .options(joinedload(Project.owner))
            .order_by(Project.created_at.desc(), Project.id.desc())
            .offset((page - 1) * PROJECTS_PER_PAGE)
            .limit(PROJECTS_PER_PAGE + 1)
            .all()
        )
        return templates.TemplateResponse(
            request, "explore.html",
            {
                "title": "Explore",
                "projects": projects[:PROJECTS_PER_PAGE],
                "has_next": len(projects) > PROJECTS_PER_PAGE,
                "page": page,
                "tab": tab,
            },
        )

    if tab == "people":
        people = (
            db.query(User)
            .order_by(User.username)
            .offset((page - 1) * PEOPLE_PER_PAGE)
            .limit(PEOPLE_PER_PAGE + 1)
            .all()
        )
        return templates.TemplateResponse(
            request, "explore.html",
            {
                "title": "Explore",
                "people": people[:PEOPLE_PER_PAGE],
                "has_next": len(people) > PEOPLE_PER_PAGE,
                "page": page,
                "tab": tab,
            },
        )

    query = (
        db.query(Post)
        .options(joinedload(Post.author))  # load authors in the same query, not one query per post
        .filter(Post.published == True, Post.visibility == "public")
    )
    if tab == "following":
        followed_ids = select(Follow.followed_id).where(
            Follow.follower_id == viewer.id, Follow.status == "accepted"
        )
        query = query.filter(Post.author_id.in_(followed_ids))

    # One extra row tells us whether there is another page.
    posts = (
        query.order_by(Post.date_posted.desc(), Post.id.desc())
        .offset((page - 1) * POSTS_PER_PAGE)
        .limit(POSTS_PER_PAGE + 1)
        .all()
    )
    return templates.TemplateResponse(
        request, "explore.html",
        {
            "title": "Explore",
            "posts": posts[:POSTS_PER_PAGE],
            "has_next": len(posts) > POSTS_PER_PAGE,
            "page": page,
            "tab": tab,
            "viewer": viewer,
        },
    )


@app.get("/blog", include_in_schema=False)
def old_devlog_page():
    """Keeps old links to the devlog page working."""
    return redirect_to("/explore")


def redirect_to(url: str) -> RedirectResponse:
    # 303 makes the browser follow with a GET, so refreshing doesn't submit a form twice.
    return RedirectResponse(url=url, status_code=status.HTTP_303_SEE_OTHER)


def get_own_post(post_id: int, viewer: User, db: Session) -> Post:
    """Return the post if viewer wrote it, otherwise raise 404 or 403."""
    post = db.get(Post, post_id)
    if post is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Post not found")
    if post.author_id != viewer.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You can only change your own posts")
    return post


def post_form(request: Request, title: str = "", content: str = "", post: Post | None = None, error: str | None = None):
    """Render the write/edit form. post is None when writing a new one."""
    return templates.TemplateResponse(
        request, "post_form.html",
        {
            "title": "Edit post" if post else "Write a post",
            "post_title": title,
            "post_content": content,
            "post": post,
            "error": error,
            "title_max_length": TITLE_MAX_LENGTH,
        },
        status_code=status.HTTP_400_BAD_REQUEST if error else status.HTTP_200_OK,
    )


def clean_text(text: str) -> str:
    # Postgres text can't hold null characters, so they would crash the query.
    return text.replace("\x00", "").strip()


def post_error(title: str, content: str) -> str | None:
    """Return what is wrong with the post, or None if it is fine."""
    if not title or not content:
        return "A post needs a title and some content."
    if len(title) > TITLE_MAX_LENGTH:
        return f"Titles can be at most {TITLE_MAX_LENGTH} characters."
    return None


# Must stay above /blog/{blog_id}, which would otherwise try to read "new" as an id.
@app.get("/blog/new", include_in_schema=False)
def new_post_page(request: Request, db: Session = Depends(get_db)):
    if current_user(request, db) is None:
        return redirect_to("/login")
    return post_form(request)


@app.post("/blog/new", include_in_schema=False)
def new_post(request: Request, title: str = Form(""), content: str = Form(""), db: Session = Depends(get_db)):
    viewer = current_user(request, db)
    if viewer is None:
        return redirect_to("/login")

    title, content = clean_text(title), clean_text(content)
    error = post_error(title, content)
    if error:
        return post_form(request, title, content, error=error)

    post = Post(author_id=viewer.id, title=title, content=content, visibility="public")
    db.add(post)
    db.commit()
    return redirect_to(f"/blog/{post.id}")


@app.get("/blog/{blog_id}/edit", include_in_schema=False)
def edit_post_page(request: Request, blog_id: int, db: Session = Depends(get_db)):
    viewer = current_user(request, db)
    if viewer is None:
        return redirect_to("/login")
    post = get_own_post(blog_id, viewer, db)
    return post_form(request, post.title, post.content, post=post)


@app.post("/blog/{blog_id}/edit", include_in_schema=False)
def edit_post(
    request: Request,
    blog_id: int,
    title: str = Form(""),
    content: str = Form(""),
    db: Session = Depends(get_db),
):
    viewer = current_user(request, db)
    if viewer is None:
        return redirect_to("/login")
    post = get_own_post(blog_id, viewer, db)

    title, content = clean_text(title), clean_text(content)
    error = post_error(title, content)
    if error:
        return post_form(request, title, content, post=post, error=error)

    post.title = title
    post.content = content
    db.commit()
    return redirect_to(f"/blog/{blog_id}")


@app.post("/blog/{blog_id}/delete", include_in_schema=False)
def delete_post(request: Request, blog_id: int, db: Session = Depends(get_db)):
    viewer = current_user(request, db)
    if viewer is None:
        return redirect_to("/login")
    post = get_own_post(blog_id, viewer, db)

    # Likes reference the post, so Postgres refuses the delete while any remain.
    db.query(Like).filter(Like.post_id == post.id).delete()
    db.delete(post)
    db.commit()
    return redirect_to(f"/profile/{viewer.username}")


@app.get("/blog/{blog_id}", include_in_schema=False, name="blog_detail")
def blog_detail(request: Request, blog_id: int, db: Session = Depends(get_db)):
    post = (
        db.query(Post)
        .filter(Post.id == blog_id, Post.published == True, Post.visibility == "public")
        .first()
    )
    if post is None:
        raise HTTPException(status_code=404, detail="Post not found")
    return templates.TemplateResponse(
        request, "blog_detail.html",
        {"title": post.title, "blog": post, "viewer": current_user(request, db)},
    )


'''
Tech projects: shown on /profile/{username}/projects, changed only by their owner
'''
PROJECT_NAME_MAX_LENGTH = 100


@app.get("/projects", include_in_schema=False)
def old_projects_page():
    """Keeps old links to the shared projects page working."""
    return redirect_to("/explore")


def get_own_project(project_id: int, viewer: User, db: Session) -> Project:
    """Return the project if viewer owns it, otherwise raise 404 or 403."""
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    if project.owner_id != viewer.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You can only change your own projects")
    return project


def project_form(
    request: Request,
    viewer: User,
    name: str = "",
    description: str = "",
    project: Project | None = None,
    error: str | None = None,
):
    """Render the add/edit form. project is None when adding a new one."""
    return templates.TemplateResponse(
        request, "project_form.html",
        {
            "title": "Edit project" if project else "Add a project",
            "viewer": viewer,
            "project_name": name,
            "project_description": description,
            "project": project,
            "error": error,
            "name_max_length": PROJECT_NAME_MAX_LENGTH,
        },
        status_code=status.HTTP_400_BAD_REQUEST if error else status.HTTP_200_OK,
    )


def project_error(name: str) -> str | None:
    """Return what is wrong with the project, or None if it is fine."""
    if not name:
        return "A project needs a name."
    if len(name) > PROJECT_NAME_MAX_LENGTH:
        return f"Names can be at most {PROJECT_NAME_MAX_LENGTH} characters."
    return None


def make_slug(name: str) -> str:
    # Slugs are unique across all users, so the random ending lets two people use the same name.
    words = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "project"
    return f"{words}-{secrets.token_hex(4)}"


@app.get("/projects/new", include_in_schema=False)
def new_project_page(request: Request, db: Session = Depends(get_db)):
    viewer = current_user(request, db)
    if viewer is None:
        return redirect_to("/login")
    return project_form(request, viewer)


@app.post("/projects/new", include_in_schema=False)
def new_project(request: Request, name: str = Form(""), description: str = Form(""), db: Session = Depends(get_db)):
    viewer = current_user(request, db)
    if viewer is None:
        return redirect_to("/login")

    name, description = clean_text(name), clean_text(description)
    error = project_error(name)
    if error:
        return project_form(request, viewer, name, description, error=error)

    db.add(Project(owner_id=viewer.id, name=name, description=description, slug=make_slug(name)))
    db.commit()
    return redirect_to(f"/profile/{viewer.username}/projects")


@app.get("/projects/{project_id}/edit", include_in_schema=False)
def edit_project_page(request: Request, project_id: int, db: Session = Depends(get_db)):
    viewer = current_user(request, db)
    if viewer is None:
        return redirect_to("/login")
    project = get_own_project(project_id, viewer, db)
    return project_form(request, viewer, project.name, project.description or "", project=project)


@app.post("/projects/{project_id}/edit", include_in_schema=False)
def edit_project(
    request: Request,
    project_id: int,
    name: str = Form(""),
    description: str = Form(""),
    db: Session = Depends(get_db),
):
    viewer = current_user(request, db)
    if viewer is None:
        return redirect_to("/login")
    project = get_own_project(project_id, viewer, db)

    name, description = clean_text(name), clean_text(description)
    error = project_error(name)
    if error:
        return project_form(request, viewer, name, description, project=project, error=error)

    project.name = name
    project.description = description
    db.commit()
    return redirect_to(f"/profile/{viewer.username}/projects")


@app.post("/projects/{project_id}/delete", include_in_schema=False)
def delete_project(request: Request, project_id: int, db: Session = Depends(get_db)):
    viewer = current_user(request, db)
    if viewer is None:
        return redirect_to("/login")
    # Posts linked to the project are kept: SQLAlchemy clears their project_id first.
    db.delete(get_own_project(project_id, viewer, db))
    db.commit()
    return redirect_to(f"/profile/{viewer.username}/projects")


'''
Api for blogs
'''

@app.get("/api/blog", response_model=list[BlogResponse])
def api_get_blogs(db: Session = Depends(get_db)):
    return (
        db.query(Post)
        .filter(Post.published == True, Post.visibility == "public")
        .order_by(Post.date_posted.desc())
        .all()
    )


@app.get("/api/blog/{blog_id}", response_model=BlogResponse)
def get_blog_api(blog_id: int, db: Session = Depends(get_db)):
    post = (
        db.query(Post)
        .filter(Post.id == blog_id, Post.published == True, Post.visibility == "public")
        .first()
    )
    if post is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Blog not found")
    return post


'''
Create Blog
'''

@app.post("/api/blog", response_model=BlogResponse, status_code=status.HTTP_201_CREATED)
def create_blog(payload: BlogCreate, request : Request, db: Session = Depends(get_db)):
    viewer = current_user(request, db)

    if viewer is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Log in to post")
    post = Post(
    author_id=viewer.id,
    title=payload.title,
    content=payload.content,
    visibility="public",
    )
    db.add(post)
    db.commit()
    db.refresh(post)

    return {
        "id": post.id,
        "author": viewer.username,
        "title": post.title,
        "content": post.content,
        "date_posted": str(post.date_posted),
    }


def get_events():
    return [
        {"id": 1, "title": "Gym", "top": 480, "height": 60, "colour": "#0d6efd"},        # 08:00
        {"id": 2, "title": "Deep work", "top": 600, "height": 120, "colour": "#dc3545"}, # 10:00
    ]




'''
exception handler
'''
@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exception: StarletteHTTPException):
    if request.url.path.startswith("/api"):
        return JSONResponse(status_code=exception.status_code, 
                            content={"detail": exception.detail})
    
    return templates.TemplateResponse(
        request, "error.html",
        {
        "status_code": exception.status_code, 
        "message": exception.detail
        },
        status_code=exception.status_code,
    )

'''
exception handler validaiton 
'''
@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exception: RequestValidationError):
    if request.url.path.startswith("/api"):
        return JSONResponse(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, 
                            content={"detail": exception.errors()})
    
    return templates.TemplateResponse(
        request, "error.html",
        {
        "status_code": status.HTTP_422_UNPROCESSABLE_CONTENT, 
        "message": "Invalid request"
        },
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
    )

'''
POST /register - creates a new user account from the signup form.
Expects form fields: username, password, confirm_password, biography.
'''
@app.post("/register", include_in_schema=False)
def register(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    confirm_password: str = Form(...),
    biography: str = Form(""),
    db: Session = Depends(get_db),
):
    if password != confirm_password:
        return templates.TemplateResponse(
            request, "register.html",
            {"error": "Passwords do not match"},
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    error = username_error(username)
    if error:
        return templates.TemplateResponse(
            request, "register.html",
            {"error": error},
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    existing = db.query(User).filter(User.username == username).first()
    if existing:
        return templates.TemplateResponse(
            request, "register.html",
            {"error": "Username already taken"},
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    user = User(
        username=username,
        hashed_password=hash_password(password),
        biography=biography,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    request.session["user_id"] = user.id
    return RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)

'''
POST /login - authenticates a user against the users table and starts a session.
Expects form fields: username, password.
'''
@app.post("/login", include_in_schema=False)
def login(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
):
    user = db.query(User).filter(User.username == username).first()
    if not user or not verify_password(password, user.hashed_password): # type: ignore
        return templates.TemplateResponse(
            request, "login.html",
            {"error": "Invalid username or password"},
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    request.session["user_id"] = user.id
    return RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)

'''
Logout
'''
@app.post("/logout", include_in_schema=False)
def logout(request: Request):
    request.session.clear()
    return RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)

'''
Follow
'''

def current_user(request: Request, db: Session) -> User | None:
    """Return the logged-in User, or None when logged out or the account no longer exists."""
    user_id = request.session.get("user_id")
    return db.get(User, user_id) if user_id else None



@app.post("/profile/{username}/follow", include_in_schema=False)
def toggle_follow(request: Request, username: str, db: Session = Depends(get_db)):
    viewer = current_user(request, db)
    if viewer is None:
        return RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)

    target = db.query(User).filter(User.username == username).first()
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if target.id == viewer.id: # type: ignore
        return RedirectResponse(url=f"/profile/{username}", status_code=status.HTTP_303_SEE_OTHER)
    
    existing = db.get(Follow, (viewer.id, target.id))
    if existing:
        db.delete(existing)
    else:
        db.add(Follow(follower_id=viewer.id, followed_id=target.id))
    db.commit()

    return RedirectResponse(url=f"/profile/{username}", status_code=status.HTTP_303_SEE_OTHER)

'''
Search people and posts
'''
@app.get("/search", include_in_schema=False)
def search(request: Request, q: str = "", db: Session = Depends(get_db)):
    q = clean_text(q)
    users, posts = [], []
    if q:
        users = (
            db.query(User)
            .filter(User.username.icontains(q, autoescape=True))
            .order_by(User.username)
            .limit(20)
            .all()
        )
        posts = (
            db.query(Post)
            .options(joinedload(Post.author))
            .filter(
                Post.published == True,
                Post.visibility == "public",
                or_(Post.title.icontains(q, autoescape=True), Post.content.icontains(q, autoescape=True)),
            )
            .order_by(Post.date_posted.desc(), Post.id.desc())
            .limit(20)
            .all()
        )
    return templates.TemplateResponse(
        request, "search.html",
        {"title": "Search", "q": q, "users": users, "posts": posts},
    )

from fastapi import FastAPI, Request, status, HTTPException, Depends, Form
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pathlib import Path
from datetime import date
from schemas import BlogCreate, BlogResponse

from .database import Base, engine, get_db
from .models import Follow, Post, User
from .auth import hash_password, verify_password

from sqlalchemy.orm import Session

# Password hashing helpers are defined in app/auth.py.

BASE_DIR = Path(__file__).resolve().parent   # always point to /Website/app, wherever you run from
app = FastAPI()
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")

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
@app.get("/", include_in_schema=False)
def home(request: Request, db: Session = Depends(get_db)):
    recent_posts = (
        db.query(Post)
        .filter(Post.published == True, Post.visibility == "public")
        .order_by(Post.date_posted.desc())
        .limit(3)
        .all()
    )
    latest_post = recent_posts[0] if recent_posts else None
    return templates.TemplateResponse(
        request, "index.html",
        {"recent_posts": recent_posts, "latest_post": latest_post},
    )

'''
Tech Projects
'''
@app.get("/projects", include_in_schema=False)
def tech_projects(request: Request):
    return templates.TemplateResponse(request, "techproject.html", {})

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


@app.get("/profile/{username}", include_in_schema=False)
def profile_page(request: Request, username: str, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == username).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    viewer = current_user(request, db)
    is_following = viewer is not None and db.get(Follow, (viewer.id, user.id)) is not None
    follower_count = db.query(Follow).filter(Follow.followed_id == user.id, Follow.status == "accepted").count()
    following_count = db.query(Follow).filter(Follow.follower_id == user.id, Follow.status == "accepted").count()

    user_posts = (
        db.query(Post)
        .filter(Post.author_id == user.id, Post.published == True, Post.visibility == "public")
        .order_by(Post.date_posted.desc())
        .all()
    )
    return templates.TemplateResponse(
        request, "profile.html",
        {
            "profile_user": user,
            "posts": user_posts,
            "viewer": viewer,
            "is_following": is_following,
            "follower_count": follower_count,
            "following_count": following_count,
        },
    )
'''devlog pages'''

@app.get("/blog", include_in_schema=False)
def blog_list(request: Request, db: Session = Depends(get_db)):
    posts = (
        db.query(Post)
        .filter(Post.published == True, Post.visibility == "public")
        .order_by(Post.date_posted.desc())
        .all()
    )
    return templates.TemplateResponse(request, "blog.html", {"blogs": posts})

@app.get("/blog/{blog_id}", include_in_schema=False, name="blog_detail")
def blog_detail(request: Request, blog_id: int, db: Session = Depends(get_db)):
    post = (
        db.query(Post)
        .filter(Post.id == blog_id, Post.published == True, Post.visibility == "public")
        .first()
    )
    if post is None:
        raise HTTPException(status_code=404, detail="Post not found")
    return templates.TemplateResponse(request, "blog_detail.html", {"blog": post})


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
    if not user or not verify_password(password, user.hashed_password):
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
    if target.id == viewer.id:
        return RedirectResponse(url=f"/profile/{username}", status_code=status.HTTP_303_SEE_OTHER)
    
    existing = db.get(Follow, (viewer.id, target.id))
    if existing:
        db.delete(existing)
    else:
        db.add(Follow(follower_id=viewer.id, followed_id=target.id))
    db.commit()

    return RedirectResponse(url=f"/profile/{username}", status_code=status.HTTP_303_SEE_OTHER)

'''
Find users: search
'''
@app.get("/search", include_in_schema=False)
def search(request: Request, q: str = "", db: Session = Depends(get_db)):
    q = q.strip()
    users = []
    if q:
        users = (
            db.query(User)
            .filter(User.username.icontains(q, autoescape=True))
            .order_by(User.username)
            .limit(20)
            .all()
        )
    return templates.TemplateResponse(request, "search.html", {"q": q, "users": users})

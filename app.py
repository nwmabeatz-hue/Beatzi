import os, json, hmac, hashlib, time, urllib.parse, uuid
from pathlib import Path
from datetime import datetime, timezone
from decimal import Decimal
import httpx
from fastapi import FastAPI, Request, HTTPException, UploadFile, File, Form
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import create_engine, String, Integer, Boolean, DateTime, Numeric, ForeignKey, Text, select, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker, relationship

APP_NAME = "Beatzi"
BOT_TOKEN = os.getenv("BOT_TOKEN", "")
ADMIN_IDS = {int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip().isdigit()}
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./beatzi.db")
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {})
Session = sessionmaker(bind=engine, expire_on_commit=False)

class Base(DeclarativeBase): pass

class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    telegram_id: Mapped[int] = mapped_column(Integer, unique=True, index=True)
    username: Mapped[str] = mapped_column(String(100), default="")
    display_name: Mapped[str] = mapped_column(String(160), default="")
    language: Mapped[str] = mapped_column(String(2), default="fa")
    banned: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))

class Beat(Base):
    __tablename__ = "beats"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    seller_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(180))
    genre: Mapped[str] = mapped_column(String(80), default="Other")
    price_toman: Mapped[int] = mapped_column(Integer)
    audio_path: Mapped[str] = mapped_column(Text)
    cover_path: Mapped[str] = mapped_column(Text, default="")
    approved: Mapped[bool] = mapped_column(Boolean, default=False)
    views: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))

class Purchase(Base):
    __tablename__ = "purchases"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    buyer_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    beat_id: Mapped[int] = mapped_column(ForeignKey("beats.id"), index=True)
    amount_toman: Mapped[int] = mapped_column(Integer)
    commission_toman: Mapped[int] = mapped_column(Integer)
    seller_due_toman: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    payment_ref: Mapped[str] = mapped_column(String(120), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))

Base.metadata.create_all(engine)
app = FastAPI(title="Beatzi API", version="0.1.0")
Path("uploads").mkdir(exist_ok=True)
app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")
app.mount("/static", StaticFiles(directory="static"), name="static")

def verify_init_data(init_data: str):
    if not BOT_TOKEN:
        raise HTTPException(503, "BOT_TOKEN is not configured")
    parsed = dict(urllib.parse.parse_qsl(init_data, keep_blank_values=True))
    received = parsed.pop("hash", None)
    if not received: raise HTTPException(401, "Missing Telegram hash")
    data_check = "\n".join(f"{k}={v}" for k, v in sorted(parsed.items()))
    secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    calculated = hmac.new(secret, data_check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(calculated, received): raise HTTPException(401, "Invalid Telegram init data")
    if int(time.time()) - int(parsed.get("auth_date", "0")) > 86400: raise HTTPException(401, "Telegram session expired")
    return json.loads(parsed["user"])

def get_user(db, telegram_user, language="fa"):
    u = db.scalar(select(User).where(User.telegram_id == int(telegram_user["id"])))
    if not u:
        u = User(telegram_id=int(telegram_user["id"]), username=telegram_user.get("username",""),
                 display_name=" ".join(filter(None,[telegram_user.get("first_name",""),telegram_user.get("last_name","")])), language=language)
        db.add(u); db.commit(); db.refresh(u)
    if u.banned: raise HTTPException(403, "Account restricted")
    return u

async def telegram_send(chat_id, text, keyboard=None):
    if not BOT_TOKEN: return
    payload={"chat_id":chat_id,"text":text}
    if keyboard: payload["reply_markup"]=json.dumps(keyboard)
    async with httpx.AsyncClient(timeout=15) as client:
        await client.post(f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage", json=payload)

@app.get("/", response_class=HTMLResponse)
def home():
    return Path("static/index.html").read_text(encoding="utf-8")

@app.get("/health")
def health(): return {"ok": True, "service": "Beatzi", "commission_percent": 13}

@app.post("/telegram/webhook")
async def telegram_webhook(request: Request):
    update = await request.json()
    msg = update.get("message", {})
    chat = msg.get("chat", {})
    text_in = msg.get("text", "")
    if chat.get("id") and text_in.startswith("/start"):
        keyboard={"inline_keyboard":[[{"text":"🎧 Open Beatzi","web_app":{"url":os.getenv("WEBAPP_URL","https://example.com")}}]]}
        await telegram_send(chat["id"], "Welcome to Beatzi! Discover and buy beats from independent producers.", keyboard)
    return {"ok": True}

@app.get("/api/beats")
def list_beats(q: str = "", genre: str = "", sort: str = "new"):
    with Session() as db:
        stmt=select(Beat).where(Beat.approved == True)
        if q: stmt=stmt.where(Beat.title.ilike(f"%{q}%"))
        if genre: stmt=stmt.where(Beat.genre == genre)
        stmt=stmt.order_by(Beat.views.desc() if sort=="popular" else Beat.created_at.desc()).limit(100)
        rows=db.scalars(stmt).all()
        return [{"id":b.id,"title":b.title,"genre":b.genre,"price_toman":b.price_toman,"views":b.views,
                 "cover":b.cover_path,"preview":b.audio_path} for b in rows]

@app.post("/api/beats")
async def submit_beat(request: Request, title: str=Form(...), genre: str=Form("Other"),
                      price_toman: int=Form(...), audio: UploadFile=File(...), cover: UploadFile|None=File(None)):
    init_data=request.headers.get("X-Telegram-Init-Data","")
    tg=verify_init_data(init_data)
    if price_toman < 1000 or price_toman > 500000000: raise HTTPException(400,"Invalid price")
    if audio.content_type not in ("audio/mpeg","audio/mp3","audio/wav","audio/x-wav","audio/ogg","audio/mp4","application/octet-stream"):
        raise HTTPException(400,"Unsupported audio format")
    ext=Path(audio.filename or "beat.mp3").suffix.lower() or ".mp3"
    if ext not in (".mp3",".wav",".ogg",".m4a"): raise HTTPException(400,"Audio must be MP3, WAV, OGG or M4A")
    with Session() as db:
        user=get_user(db,tg)
        aid=f"{uuid.uuid4().hex}{ext}"
        ap=Path("uploads")/aid
        data=await audio.read()
        if len(data)>30*1024*1024: raise HTTPException(413,"Audio max size is 30 MB")
        ap.write_bytes(data)
        cp=""
        if cover:
            cext=Path(cover.filename or "cover.jpg").suffix.lower() or ".jpg"
            if cext not in (".jpg",".jpeg",".png",".webp"): raise HTTPException(400,"Cover must be JPG, PNG or WEBP")
            cdata=await cover.read()
            if len(cdata)>5*1024*1024: raise HTTPException(413,"Cover max size is 5 MB")
            cp=f"/uploads/{uuid.uuid4().hex}{cext}"
            Path(cp.lstrip("/")).write_bytes(cdata)
        b=Beat(seller_id=user.id,title=title[:180],genre=genre[:80],price_toman=price_toman,audio_path=f"/uploads/{aid}",cover_path=cp)
        db.add(b); db.commit(); db.refresh(b)
        return {"ok":True,"id":b.id,"status":"pending_review"}

@app.post("/api/beats/{beat_id}/view")
def view_beat(beat_id:int):
    with Session() as db:
        b=db.get(Beat,beat_id)
        if not b or not b.approved: raise HTTPException(404,"Beat not found")
        b.views+=1; db.commit()
        return {"views":b.views}

@app.post("/api/purchases/{beat_id}")
def create_purchase(beat_id:int, request:Request):
    raise HTTPException(501,"Payment gateway is not connected yet. No real charge was made.")

@app.get("/api/me")
def me(request:Request):
    tg=verify_init_data(request.headers.get("X-Telegram-Init-Data",""))
    with Session() as db:
        u=get_user(db,tg)
        return {"telegram_id":u.telegram_id,"name":u.display_name,"username":u.username,"language":u.language}

def require_admin(request:Request):
    tg=verify_init_data(request.headers.get("X-Telegram-Init-Data",""))
    if int(tg["id"]) not in ADMIN_IDS: raise HTTPException(403,"Admin only")
    return tg

@app.get("/api/admin/summary")
def admin_summary(request:Request):
    require_admin(request)
    with Session() as db:
        return {"users":db.scalar(select(func.count()).select_from(User)),
                "beats_pending":db.scalar(select(func.count()).select_from(Beat).where(Beat.approved==False)),
                "sales_paid":db.scalar(select(func.count()).select_from(Purchase).where(Purchase.status=="paid")),
                "platform_revenue_toman":db.scalar(select(func.coalesce(func.sum(Purchase.commission_toman),0)).where(Purchase.status=="paid"))}

@app.get("/api/admin/pending")
def admin_pending(request:Request):
    require_admin(request)
    with Session() as db:
        return [{"id":b.id,"title":b.title,"genre":b.genre,"price_toman":b.price_toman,"audio":b.audio_path,"cover":b.cover_path}
                for b in db.scalars(select(Beat).where(Beat.approved==False).order_by(Beat.created_at)).all()]

@app.post("/api/admin/beats/{beat_id}/approve")
def approve_beat(beat_id:int, request:Request):
    require_admin(request)
    with Session() as db:
        b=db.get(Beat,beat_id)
        if not b: raise HTTPException(404,"Beat not found")
        b.approved=True; db.commit()
        return {"ok":True}

@app.post("/api/admin/beats/{beat_id}/reject")
def reject_beat(beat_id:int, request:Request):
    require_admin(request)
    with Session() as db:
        b=db.get(Beat,beat_id)
        if not b: raise HTTPException(404,"Beat not found")
        db.delete(b); db.commit()
        return {"ok":True}

@app.post("/api/admin/users/{telegram_id}/ban")
def ban_user(telegram_id:int, request:Request):
    require_admin(request)
    with Session() as db:
        u=db.scalar(select(User).where(User.telegram_id==telegram_id))
        if not u: raise HTTPException(404,"User not found")
        u.banned=True; db.commit()
        return {"ok":True}

@app.get("/api/admin/sales")
def admin_sales(request:Request):
    require_admin(request)
    with Session() as db:
        return [{"id":p.id,"buyer_id":p.buyer_id,"beat_id":p.beat_id,"amount_toman":p.amount_toman,
                 "commission_toman":p.commission_toman,"seller_due_toman":p.seller_due_toman,"status":p.status}
                for p in db.scalars(select(Purchase).order_by(Purchase.created_at.desc()).limit(500)).all()]

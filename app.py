from datetime import datetime, timedelta, timezone
from decimal import Decimal
import os

from fastapi import FastAPI, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordBearer
from jose import jwt, JWTError
from passlib.context import CryptContext
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import create_engine, String, Boolean, DateTime, Numeric, ForeignKey, JSON, select, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker, Session

SECRET_KEY = os.getenv("SECRET_KEY", "CHANGE-ME-IN-RENDER")
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./strikehop.db")
ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "").strip().lower()

if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+psycopg://", 1)
elif DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)

CORS_ORIGINS = [
    x.strip() for x in os.getenv(
        "CORS_ORIGINS",
        "https://playful-crisp-3f4106.netlify.app"
    ).split(",") if x.strip()
]

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, pool_pre_ping=True, connect_args=connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

class Base(DeclarativeBase):
    pass

class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(160))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(30), default="user")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

class Wallet(Base):
    __tablename__ = "wallets"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), unique=True, index=True)
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    balance: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"))

class LedgerEntry(Base):
    __tablename__ = "ledger_entries"
    id: Mapped[int] = mapped_column(primary_key=True)
    wallet_id: Mapped[int] = mapped_column(ForeignKey("wallets.id"), index=True)
    entry_type: Mapped[str] = mapped_column(String(40))
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    reference: Mapped[str] = mapped_column(String(120), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

class Bet(Base):
    __tablename__ = "bets"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    selections: Mapped[list] = mapped_column(JSON)
    total_odds: Mapped[Decimal] = mapped_column(Numeric(12, 4))
    stake: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    possible_payout: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    status: Mapped[str] = mapped_column(String(30), default="pending_demo")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

Base.metadata.create_all(bind=engine)

class RegisterRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=160)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)

class LoginRequest(BaseModel):
    email: EmailStr
    password: str

class Selection(BaseModel):
    event_id: str
    market_id: str
    outcome_id: str
    quoted_odds: Decimal = Field(gt=1)

class PlaceBetRequest(BaseModel):
    selections: list[Selection] = Field(min_length=1, max_length=20)
    stake: Decimal = Field(gt=0, le=10000)

class DemoAmount(BaseModel):
    amount: Decimal = Field(gt=0, le=10000)

class AdminBalanceAdjustment(BaseModel):
    amount: Decimal = Field(ge=-10000, le=10000)
    reason: str = Field(min_length=3, max_length=120)

class AdminUserStatus(BaseModel):
    is_active: bool

class AdminBetStatus(BaseModel):
    status: str = Field(pattern="^(pending_demo|won_demo|lost_demo|void_demo)$")

pwd = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2 = OAuth2PasswordBearer(tokenUrl="/api/auth/login")

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def token_for(user_id: int) -> str:
    exp = datetime.now(timezone.utc) + timedelta(hours=12)
    return jwt.encode({"sub": str(user_id), "exp": exp}, SECRET_KEY, algorithm="HS256")

def current_user(token: str = Depends(oauth2), db: Session = Depends(get_db)) -> User:
    try:
        user_id = int(jwt.decode(token, SECRET_KEY, algorithms=["HS256"])["sub"])
    except (JWTError, KeyError, ValueError):
        raise HTTPException(status_code=401, detail="Token inválido")
    user = db.get(User, user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="Usuario no disponible")
    if ADMIN_EMAIL and user.email.lower() == ADMIN_EMAIL and user.role != "admin":
        user.role = "admin"
        db.commit()
        db.refresh(user)
    return user

def admin_user(user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Acceso administrativo requerido")
    return user

app = FastAPI(
    title="STRIKEHOP API",
    version="0.3.0",
    description="Backend STRIKEHOP con panel administrativo demo. No procesa dinero real."
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/")
def root():
    return {"service": "STRIKEHOP API", "status": "online", "version": "0.3.0", "docs": "/docs"}

@app.get("/health")
def health():
    return {"status": "ok"}

@app.post("/api/auth/register", status_code=201)
def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    email = payload.email.lower()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=409, detail="Correo ya registrado")
    role = "admin" if ADMIN_EMAIL and email == ADMIN_EMAIL else "user"
    user = User(
        full_name=payload.full_name,
        email=email,
        password_hash=pwd.hash(payload.password),
        role=role,
    )
    db.add(user)
    db.flush()
    db.add(Wallet(user_id=user.id))
    db.commit()
    db.refresh(user)
    return {
        "id": user.id,
        "full_name": user.full_name,
        "email": user.email,
        "role": user.role,
        "is_verified": user.is_verified,
    }

@app.post("/api/auth/login")
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == payload.email.lower()).first()
    if not user or not pwd.verify(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Credenciales incorrectas")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Cuenta bloqueada")
    if ADMIN_EMAIL and user.email.lower() == ADMIN_EMAIL and user.role != "admin":
        user.role = "admin"
        db.commit()
    return {"access_token": token_for(user.id), "token_type": "bearer", "role": user.role}

@app.get("/api/users/me")
def me(user: User = Depends(current_user)):
    return {
        "id": user.id,
        "full_name": user.full_name,
        "email": user.email,
        "role": user.role,
        "is_verified": user.is_verified,
    }

@app.get("/api/wallet")
def wallet(user: User = Depends(current_user), db: Session = Depends(get_db)):
    w = db.query(Wallet).filter(Wallet.user_id == user.id).one()
    return {"currency": w.currency, "balance": str(w.balance)}

@app.post("/api/wallet/demo-deposit")
def demo_deposit(payload: DemoAmount, user: User = Depends(current_user), db: Session = Depends(get_db)):
    w = db.execute(select(Wallet).where(Wallet.user_id == user.id).with_for_update()).scalar_one()
    w.balance += payload.amount
    db.add(LedgerEntry(
        wallet_id=w.id,
        entry_type="demo_deposit",
        amount=payload.amount,
        reference=f"DEMO-{user.id}-{int(datetime.utcnow().timestamp())}"
    ))
    db.commit()
    db.refresh(w)
    return {"currency": w.currency, "balance": str(w.balance)}

@app.post("/api/bets", status_code=201)
def place_bet(payload: PlaceBetRequest, user: User = Depends(current_user), db: Session = Depends(get_db)):
    total = Decimal("1")
    selections = []
    for item in payload.selections:
        total *= item.quoted_odds
        selections.append(item.model_dump(mode="json"))

    w = db.execute(select(Wallet).where(Wallet.user_id == user.id).with_for_update()).scalar_one()
    if w.balance < payload.stake:
        raise HTTPException(status_code=400, detail="Saldo insuficiente")

    possible = (payload.stake * total).quantize(Decimal("0.01"))
    bet = Bet(
        user_id=user.id,
        selections=selections,
        total_odds=total,
        stake=payload.stake,
        possible_payout=possible,
        status="pending_demo",
    )
    db.add(bet)
    db.flush()
    w.balance -= payload.stake
    db.add(LedgerEntry(
        wallet_id=w.id,
        entry_type="bet_debit",
        amount=-payload.stake,
        reference=f"BET-{bet.id}",
    ))
    db.commit()
    db.refresh(bet)
    return {
        "id": bet.id,
        "status": bet.status,
        "total_odds": str(bet.total_odds),
        "stake": str(bet.stake),
        "possible_payout": str(bet.possible_payout),
    }

@app.get("/api/bets")
def list_bets(user: User = Depends(current_user), db: Session = Depends(get_db)):
    bets = db.query(Bet).filter(Bet.user_id == user.id).order_by(Bet.id.desc()).limit(100).all()
    return [{
        "id": b.id,
        "status": b.status,
        "total_odds": str(b.total_odds),
        "stake": str(b.stake),
        "possible_payout": str(b.possible_payout),
        "created_at": b.created_at.isoformat(),
    } for b in bets]

# ---------------- ADMIN ----------------

@app.get("/api/admin/summary")
def admin_summary(_: User = Depends(admin_user), db: Session = Depends(get_db)):
    users = db.query(func.count(User.id)).scalar() or 0
    active_users = db.query(func.count(User.id)).filter(User.is_active.is_(True)).scalar() or 0
    bets = db.query(func.count(Bet.id)).scalar() or 0
    total_stakes = db.query(func.coalesce(func.sum(Bet.stake), 0)).scalar()
    wallet_total = db.query(func.coalesce(func.sum(Wallet.balance), 0)).scalar()
    return {
        "users": users,
        "active_users": active_users,
        "bets": bets,
        "total_stakes": str(total_stakes),
        "wallet_total": str(wallet_total),
    }

@app.get("/api/admin/users")
def admin_users(_: User = Depends(admin_user), db: Session = Depends(get_db)):
    rows = (
        db.query(User, Wallet)
        .outerjoin(Wallet, Wallet.user_id == User.id)
        .order_by(User.id.desc())
        .limit(500)
        .all()
    )
    return [{
        "id": user.id,
        "full_name": user.full_name,
        "email": user.email,
        "role": user.role,
        "is_active": user.is_active,
        "is_verified": user.is_verified,
        "balance": str(wallet.balance if wallet else Decimal("0.00")),
        "created_at": user.created_at.isoformat(),
    } for user, wallet in rows]

@app.patch("/api/admin/users/{user_id}/status")
def admin_set_user_status(
    user_id: int,
    payload: AdminUserStatus,
    admin: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    if target.id == admin.id and not payload.is_active:
        raise HTTPException(status_code=400, detail="No puedes bloquear tu propia cuenta")
    target.is_active = payload.is_active
    db.commit()
    return {"id": target.id, "is_active": target.is_active}

@app.post("/api/admin/users/{user_id}/balance")
def admin_adjust_balance(
    user_id: int,
    payload: AdminBalanceAdjustment,
    _: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    wallet = db.execute(
        select(Wallet).where(Wallet.user_id == user_id).with_for_update()
    ).scalar_one_or_none()
    if not wallet:
        raise HTTPException(status_code=404, detail="Billetera no encontrada")
    new_balance = wallet.balance + payload.amount
    if new_balance < 0:
        raise HTTPException(status_code=400, detail="El ajuste dejaría saldo negativo")
    wallet.balance = new_balance
    db.add(LedgerEntry(
        wallet_id=wallet.id,
        entry_type="admin_adjustment",
        amount=payload.amount,
        reference=f"ADMIN-{int(datetime.utcnow().timestamp())}-{payload.reason[:40]}",
    ))
    db.commit()
    db.refresh(wallet)
    return {"user_id": user_id, "balance": str(wallet.balance)}

@app.get("/api/admin/bets")
def admin_bets(_: User = Depends(admin_user), db: Session = Depends(get_db)):
    rows = (
        db.query(Bet, User)
        .join(User, User.id == Bet.user_id)
        .order_by(Bet.id.desc())
        .limit(500)
        .all()
    )
    return [{
        "id": bet.id,
        "user_id": user.id,
        "user_email": user.email,
        "status": bet.status,
        "stake": str(bet.stake),
        "total_odds": str(bet.total_odds),
        "possible_payout": str(bet.possible_payout),
        "created_at": bet.created_at.isoformat(),
    } for bet, user in rows]

@app.patch("/api/admin/bets/{bet_id}/status")
def admin_set_bet_status(
    bet_id: int,
    payload: AdminBetStatus,
    _: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    bet = db.execute(select(Bet).where(Bet.id == bet_id).with_for_update()).scalar_one_or_none()
    if not bet:
        raise HTTPException(status_code=404, detail="Apuesta no encontrada")
    old_status = bet.status
    if old_status != "pending_demo":
        raise HTTPException(status_code=400, detail="La apuesta ya fue liquidada")

    bet.status = payload.status

    if payload.status == "won_demo":
        wallet = db.execute(
            select(Wallet).where(Wallet.user_id == bet.user_id).with_for_update()
        ).scalar_one()
        wallet.balance += bet.possible_payout
        db.add(LedgerEntry(
            wallet_id=wallet.id,
            entry_type="bet_win_demo",
            amount=bet.possible_payout,
            reference=f"BET-WIN-{bet.id}",
        ))
    elif payload.status == "void_demo":
        wallet = db.execute(
            select(Wallet).where(Wallet.user_id == bet.user_id).with_for_update()
        ).scalar_one()
        wallet.balance += bet.stake
        db.add(LedgerEntry(
            wallet_id=wallet.id,
            entry_type="bet_void_demo",
            amount=bet.stake,
            reference=f"BET-VOID-{bet.id}",
        ))

    db.commit()
    return {"id": bet.id, "status": bet.status}

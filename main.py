from fastapi import FastAPI, HTTPException, Depends
from pydantic import BaseModel
from datetime import datetime, timedelta
from jose import jwt, JWTError
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

from sqlalchemy import create_engine, Column, Integer, String
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.ext.declarative import declarative_base

from urllib.parse import quote_plus
from passlib.context import CryptContext

import pandas as pd

# ================= FASTAPI =================
app = FastAPI()

# ================= JWT =================
SECRET_KEY = "mi_clave_secreta"
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30
security = HTTPBearer()

# ================= BCRYPT =================
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# ================= CONEXIÓN SQL SERVER =================
connection_string = (
    "DRIVER={ODBC Driver 17 for SQL Server};"
    "SERVER=host.docker.internal,1433;"
    "DATABASE=Api;"
    "UID=api_user;"
    "PWD=100301JDbs!;"
    "TrustServerCertificate=yes;"
)

DATABASE_URL = "mssql+pyodbc:///?odbc_connect=" + quote_plus(connection_string)
engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(bind=engine)
Base = declarative_base()

# ================= MODELO =================
class UsuarioDB(Base):
    __tablename__ = "usuarios"
    id = Column(Integer, primary_key=True, index=True)
    nombre = Column(String)
    edad = Column(Integer)
    email = Column(String, unique=True)
    password = Column(String)

Base.metadata.create_all(engine)

# ================= SCHEMAS =================
class UsuarioCreate(BaseModel):
    nombre: str
    edad: int
    email: str
    password: str

class UsuarioUpdate(BaseModel):
    nombre: str
    edad: int
    email: str
    password: str

class LoginData(BaseModel):
    email: str
    password: str

# ================= DB =================
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# ================= EXCEL =================
def generar_excel(db):
    usuarios = db.query(UsuarioDB).all()
    data = [{"id": u.id, "nombre": u.nombre, "edad": u.edad, "email": u.email} for u in usuarios]
    df = pd.DataFrame(data)
    
    # Sobrescribe el mismo Excel
    try:
        with pd.ExcelWriter("usuarios.xlsx", engine="openpyxl", mode="w") as writer:
            df.to_excel(writer, index=False)
    except PermissionError:
        raise HTTPException(
            status_code=500,
            detail="No se puede generar el Excel. Cierra 'usuarios.xlsx' si está abierto."
        )

# ================= TOKEN =================
def crear_token(data: dict):
    to_encode = data.copy()
    expire = datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)

def verificar_token(credentials: HTTPAuthorizationCredentials = Depends(security)):
    token = credentials.credentials
    try:
        jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        raise HTTPException(status_code=401, detail="Token inválido")

# ================= LOGIN =================
@app.post("/login")
def login(data: LoginData, db: Session = Depends(get_db)):
    user = db.query(UsuarioDB).filter(UsuarioDB.email == data.email).first()
    if not user:
        raise HTTPException(status_code=401, detail="Usuario no encontrado")
    if not pwd_context.verify(data.password, user.password):
        raise HTTPException(status_code=401, detail="Credenciales incorrectas")
    token = crear_token({"sub": user.email})
    return {"access_token": token}

# ================= CRUD =================
@app.post("/usuarios")
def crear_usuario(
    usuario: UsuarioCreate,
    db: Session = Depends(get_db),
    user=Depends(verificar_token)
):
    existe = db.query(UsuarioDB).filter(UsuarioDB.email == usuario.email).first()
    if existe:
        raise HTTPException(status_code=400, detail="Email ya utilizado")
    nuevo = UsuarioDB(
        nombre=usuario.nombre,
        edad=usuario.edad,
        email=usuario.email,
        password=pwd_context.hash(usuario.password)
    )
    db.add(nuevo)
    db.commit()
    db.refresh(nuevo)
    generar_excel(db)
    return {"mensaje": "Usuario creado", "id": nuevo.id}

@app.get("/usuarios")
def obtener_usuarios(
    db: Session = Depends(get_db),
    user=Depends(verificar_token),
    nombre: str = None,
    edad: int = None,
    email: str = None
):
    resultados = db.query(UsuarioDB)
    if nombre:
        resultados = resultados.filter(UsuarioDB.nombre.ilike(f"%{nombre}%"))
    if edad:
        resultados = resultados.filter(UsuarioDB.edad == edad)
    if email:
        resultados = resultados.filter(UsuarioDB.email.ilike(f"%{email}%"))
    return resultados.all()

@app.put("/usuarios/{usuario_id}")
def actualizar_usuario(
    usuario_id: int,
    usuario: UsuarioUpdate,
    db: Session = Depends(get_db),
    user=Depends(verificar_token)
):
    db_user = db.query(UsuarioDB).filter(UsuarioDB.id == usuario_id).first()
    if not db_user:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    existe = db.query(UsuarioDB).filter(
        UsuarioDB.email == usuario.email,
        UsuarioDB.id != usuario_id
    ).first()
    if existe:
        raise HTTPException(status_code=400, detail="Email ya utilizado")
    db_user.nombre = usuario.nombre
    db_user.edad = usuario.edad
    db_user.email = usuario.email
    db_user.password = pwd_context.hash(usuario.password)
    db.commit()
    generar_excel(db)
    return {"mensaje": "Usuario actualizado"}

@app.delete("/usuarios/{usuario_id}")
def eliminar_usuario(
    usuario_id: int,
    db: Session = Depends(get_db),
    user=Depends(verificar_token)
):
    db_user = db.query(UsuarioDB).filter(UsuarioDB.id == usuario_id).first()
    if not db_user:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    db.delete(db_user)
    db.commit()
    generar_excel(db)
    return {"mensaje": "Usuario eliminado"}

# ================= PROMEDIO =================
@app.get("/promedio-edad")
def promedio_edad(
    db: Session = Depends(get_db),
    user=Depends(verificar_token)
):
    usuarios = db.query(UsuarioDB).all()
    if not usuarios:
        return {"promedio_edad": 0}
    promedio = sum(u.edad for u in usuarios) / len(usuarios)
    return {"promedio_edad": round(promedio, 2)}
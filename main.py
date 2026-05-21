from fastapi import FastAPI, HTTPException, Depends, UploadFile, File, Form, Header
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional, List
import httpx
import os

app = FastAPI(title="Prime Exam Prep API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

SUPABASE_URL = os.getenv("SUPABASE_URL", "https://dqbqliwhdmawcafzbavx.supabase.co")
SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY")
SUPABASE_SERVICE_KEY = os.getenv("SUPABASE_SERVICE_KEY")

def anon_headers():
    return {
        "apikey": SUPABASE_ANON_KEY,
        "Authorization": f"Bearer {SUPABASE_ANON_KEY}",
        "Content-Type": "application/json",
    }

def service_headers():
    return {
        "apikey": SUPABASE_SERVICE_KEY,
        "Authorization": f"Bearer {SUPABASE_SERVICE_KEY}",
        "Content-Type": "application/json",
    }

def user_headers(token: str):
    return {
        "apikey": SUPABASE_ANON_KEY,
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }

async def get_current_user(authorization: str = Header(...)):
    token = authorization.replace("Bearer ", "")
    async with httpx.AsyncClient() as client:
        r = await client.get(f"{SUPABASE_URL}/auth/v1/user", headers=user_headers(token))
    if r.status_code != 200:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    return r.json()


# ─── HEALTH ──────────────────────────────────────────────────────────────────
@app.get("/")
def health():
    return {"status": "Prime Exam Prep API is running"}


# ─── AUTH ─────────────────────────────────────────────────────────────────────
class RegisterBody(BaseModel):
    email: str
    password: str
    name: str
    matric_no: str
    avatar_color: Optional[str] = "#1E3A8A"
    role: Optional[str] = "student"

class LoginBody(BaseModel):
    email: str
    password: str

@app.post("/auth/register")
async def register(body: RegisterBody):
    payload = {
        "email": body.email,
        "password": body.password,
        "data": {
            "name": body.name,
            "matric_no": body.matric_no,
            "avatar_color": body.avatar_color,
            "role": body.role,
        }
    }
    async with httpx.AsyncClient() as client:
        r = await client.post(f"{SUPABASE_URL}/auth/v1/signup", headers=anon_headers(), json=payload)
    data = r.json()
    if r.status_code not in (200, 201) or "error" in data:
        raise HTTPException(status_code=400, detail=data.get("error_description") or data.get("msg") or "Registration failed")
    return {"message": "Registration successful", "user": data.get("user")}

@app.post("/auth/login")
async def login(body: LoginBody):
    payload = {"email": body.email, "password": body.password}
    async with httpx.AsyncClient() as client:
        r = await client.post(
            f"{SUPABASE_URL}/auth/v1/token?grant_type=password",
            headers=anon_headers(), json=payload
        )
    data = r.json()
    if r.status_code != 200 or "error" in data:
        raise HTTPException(status_code=401, detail="Invalid email or password")
    return {
        "access_token": data.get("access_token"),
        "user": data.get("user"),
    }

@app.get("/auth/me")
async def me(current_user=Depends(get_current_user)):
    user_id = current_user["id"]
    async with httpx.AsyncClient() as client:
        r = await client.get(
            f"{SUPABASE_URL}/rest/v1/profiles?id=eq.{user_id}&select=*",
            headers=anon_headers()
        )
    profiles = r.json()
    profile = profiles[0] if profiles else {}
    return {"user": current_user, "profile": profile}


# ─── CHAT ─────────────────────────────────────────────────────────────────────
class MessageBody(BaseModel):
    content: str
    room: Optional[str] = "general"
    dm_to: Optional[str] = None
    is_ai: Optional[bool] = False

@app.get("/chat/messages")
async def get_messages(room: str = "general", limit: int = 50):
    async with httpx.AsyncClient() as client:
        r = await client.get(
            f"{SUPABASE_URL}/rest/v1/messages?room=eq.{room}&order=created_at.asc&limit={limit}&select=*",
            headers=anon_headers()
        )
    return r.json()

@app.post("/chat/messages")
async def send_message(body: MessageBody, current_user=Depends(get_current_user)):
    user_id = current_user["id"]
    async with httpx.AsyncClient() as client:
        profile_r = await client.get(
            f"{SUPABASE_URL}/rest/v1/profiles?id=eq.{user_id}&select=name",
            headers=anon_headers()
        )
    profiles = profile_r.json()
    sender_name = profiles[0]["name"] if profiles else "Student"

    payload = {
        "sender_id": user_id,
        "sender_name": sender_name,
        "content": body.content,
        "room": body.room,
        "dm_to": body.dm_to,
        "is_ai": body.is_ai,
    }
    async with httpx.AsyncClient() as client:
        r = await client.post(
            f"{SUPABASE_URL}/rest/v1/messages",
            headers={**anon_headers(), "Prefer": "return=representation"},
            json=payload
        )
    return r.json()

@app.get("/chat/dm/{other_user_id}")
async def get_dm(other_user_id: str, current_user=Depends(get_current_user)):
    me_id = current_user["id"]
    async with httpx.AsyncClient() as client:
        r = await client.get(
            f"{SUPABASE_URL}/rest/v1/messages"
            f"?room=eq.dm"
            f"&or=(and(sender_id.eq.{me_id},dm_to.eq.{other_user_id}),and(sender_id.eq.{other_user_id},dm_to.eq.{me_id}))"
            f"&order=created_at.asc&limit=100&select=*",
            headers=anon_headers()
        )
    return r.json()

@app.get("/chat/users")
async def get_users(current_user=Depends(get_current_user)):
    async with httpx.AsyncClient() as client:
        r = await client.get(
            f"{SUPABASE_URL}/rest/v1/profiles?select=id,name,matric_no,avatar_color,is_online",
            headers=anon_headers()
        )
    return r.json()


# ─── QUIZ ─────────────────────────────────────────────────────────────────────
@app.get("/quiz/courses")
async def get_courses():
    async with httpx.AsyncClient() as client:
        r = await client.get(
            f"{SUPABASE_URL}/rest/v1/courses?select=*,topics(*)",
            headers=anon_headers()
        )
    return r.json()

@app.get("/quiz/questions/{course_id}")
async def get_questions(course_id: str, topic_id: Optional[str] = None, limit: int = 45):
    query = f"course_id=eq.{course_id}&select=*"
    if topic_id:
        query += f"&topic_id=eq.{topic_id}"
    async with httpx.AsyncClient() as client:
        r = await client.get(
            f"{SUPABASE_URL}/rest/v1/questions?{query}&limit={limit}",
            headers=anon_headers()
        )
    return r.json()

class QuizResultBody(BaseModel):
    course_id: str
    score: int
    total: int
    topics_used: Optional[List[str]] = None

@app.post("/quiz/submit")
async def submit_quiz(body: QuizResultBody, current_user=Depends(get_current_user)):
    payload = {
        "student_id": current_user["id"],
        "course_id": body.course_id,
        "score": body.score,
        "total": body.total,
        "topics_used": body.topics_used,
    }
    async with httpx.AsyncClient() as client:
        r = await client.post(
            f"{SUPABASE_URL}/rest/v1/quiz_results",
            headers={**anon_headers(), "Prefer": "return=representation"},
            json=payload
        )
    return r.json()

@app.get("/quiz/results/me")
async def my_results(current_user=Depends(get_current_user)):
    user_id = current_user["id"]
    async with httpx.AsyncClient() as client:
        r = await client.get(
            f"{SUPABASE_URL}/rest/v1/quiz_results?student_id=eq.{user_id}&order=created_at.desc&select=*,courses(code,name)",
            headers=anon_headers()
        )
    return r.json()

@app.get("/quiz/leaderboard")
async def leaderboard():
    async with httpx.AsyncClient() as client:
        r = await client.get(
            f"{SUPABASE_URL}/rest/v1/leaderboard?select=*",
            headers=anon_headers()
        )
    return r.json()


# ─── STUDY MATERIALS ──────────────────────────────────────────────────────────
@app.get("/materials")
async def get_materials(course_id: Optional[str] = None):
    query = "select=*"
    if course_id:
        query += f"&course_id=eq.{course_id}"
    async with httpx.AsyncClient() as client:
        r = await client.get(
            f"{SUPABASE_URL}/rest/v1/study_materials?{query}&order=created_at.desc",
            headers=anon_headers()
        )
    return r.json()

@app.post("/materials/upload")
async def upload_material(
    file: UploadFile = File(...),
    course_id: str = Form(...),
    topic_id: str = Form(None),
    topic_name: str = Form(None),
    title: str = Form(...),
    current_user=Depends(get_current_user)
):
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are accepted")

    contents = await file.read()
    size_mb = len(contents) / (1024 * 1024)
    if size_mb > 50:
        raise HTTPException(status_code=400, detail="File too large. Max 50MB.")

    storage_path = f"{course_id}/{file.filename}"
    async with httpx.AsyncClient() as client:
        upload_r = await client.post(
            f"{SUPABASE_URL}/storage/v1/object/study-materials/{storage_path}",
            headers={
                "apikey": SUPABASE_SERVICE_KEY,
                "Authorization": f"Bearer {SUPABASE_SERVICE_KEY}",
                "Content-Type": "application/pdf",
            },
            content=contents
        )
    if upload_r.status_code not in (200, 201):
        raise HTTPException(status_code=500, detail="File upload to storage failed")

    file_url = f"{SUPABASE_URL}/storage/v1/object/public/study-materials/{storage_path}"

    payload = {
        "course_id": course_id,
        "topic_id": topic_id,
        "topic_name": topic_name,
        "title": title,
        "file_url": file_url,
        "file_size": f"{size_mb:.1f} MB",
        "uploaded_by": current_user["id"],
    }
    async with httpx.AsyncClient() as client:
        r = await client.post(
            f"{SUPABASE_URL}/rest/v1/study_materials",
            headers={**service_headers(), "Prefer": "return=representation"},
            json=payload
        )
    return r.json()

@app.delete("/materials/{material_id}")
async def delete_material(material_id: str, current_user=Depends(get_current_user)):
    async with httpx.AsyncClient() as client:
        r = await client.delete(
            f"{SUPABASE_URL}/rest/v1/study_materials?id=eq.{material_id}",
            headers=service_headers()
        )
    if r.status_code not in (200, 204):
        raise HTTPException(status_code=400, detail="Delete failed")
    return {"message": "Deleted successfully"}


# ─── ADMIN GUARD ──────────────────────────────────────────────────────────────
async def require_admin(current_user=Depends(get_current_user)):
    user_id = current_user["id"]
    async with httpx.AsyncClient() as client:
        r = await client.get(
            f"{SUPABASE_URL}/rest/v1/profiles?id=eq.{user_id}&select=role",
            headers=anon_headers()
        )
    profiles = r.json()
    if not profiles or profiles[0].get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")
    return current_user


# ─── ADMIN ────────────────────────────────────────────────────────────────────
class CourseBody(BaseModel):
    code: str
    name: str

class TopicBody(BaseModel):
    course_id: str
    name: str

class QuestionBody(BaseModel):
    course_id: str
    topic_id: Optional[str] = None
    topic_name: Optional[str] = None
    question_text: str
    option_a: str
    option_b: str
    option_c: str
    option_d: str
    correct_option: int

@app.get("/admin/users")
async def get_all_users(admin=Depends(require_admin)):
    async with httpx.AsyncClient() as client:
        r = await client.get(
            f"{SUPABASE_URL}/rest/v1/profiles?select=id,name,matric_no,role,avatar_color,is_online,created_at&order=created_at.desc",
            headers=service_headers()
        )
    users = r.json()
    return {"total": len(users), "users": users}

@app.get("/admin/users/{user_id}")
async def get_user_detail(user_id: str, admin=Depends(require_admin)):
    async with httpx.AsyncClient() as client:
        profile_r = await client.get(
            f"{SUPABASE_URL}/rest/v1/profiles?id=eq.{user_id}&select=*",
            headers=service_headers()
        )
        results_r = await client.get(
            f"{SUPABASE_URL}/rest/v1/quiz_results?student_id=eq.{user_id}&order=created_at.desc&select=*,courses(code,name)",
            headers=service_headers()
        )
    profile = profile_r.json()
    results = results_r.json()
    return {
        "profile": profile[0] if profile else {},
        "quiz_history": results,
        "total_quizzes": len(results),
    }

@app.patch("/admin/users/{user_id}/role")
async def update_user_role(user_id: str, role: str, admin=Depends(require_admin)):
    if role not in ("student", "admin"):
        raise HTTPException(status_code=400, detail="Role must be 'student' or 'admin'")
    async with httpx.AsyncClient() as client:
        r = await client.patch(
            f"{SUPABASE_URL}/rest/v1/profiles?id=eq.{user_id}",
            headers={**service_headers(), "Prefer": "return=representation"},
            json={"role": role}
        )
    return r.json()

@app.delete("/admin/users/{user_id}")
async def delete_user(user_id: str, admin=Depends(require_admin)):
    async with httpx.AsyncClient() as client:
        r = await client.delete(
            f"{SUPABASE_URL}/auth/v1/admin/users/{user_id}",
            headers=service_headers()
        )
    if r.status_code not in (200, 204):
        raise HTTPException(status_code=400, detail="Could not delete user")
    return {"message": "User deleted successfully"}

@app.post("/admin/courses")
async def add_course(body: CourseBody, admin=Depends(require_admin)):
    async with httpx.AsyncClient() as client:
        r = await client.post(
            f"{SUPABASE_URL}/rest/v1/courses",
            headers={**service_headers(), "Prefer": "return=representation"},
            json={"code": body.code.upper(), "name": body.name}
        )
    return r.json()

@app.delete("/admin/courses/{course_id}")
async def delete_course(course_id: str, admin=Depends(require_admin)):
    async with httpx.AsyncClient() as client:
        r = await client.delete(
            f"{SUPABASE_URL}/rest/v1/courses?id=eq.{course_id}",
            headers=service_headers()
        )
    return {"message": "Course deleted"}

@app.post("/admin/topics")
async def add_topic(body: TopicBody, admin=Depends(require_admin)):
    async with httpx.AsyncClient() as client:
        r = await client.post(
            f"{SUPABASE_URL}/rest/v1/topics",
            headers={**service_headers(), "Prefer": "return=representation"},
            json={"course_id": body.course_id, "name": body.name}
        )
    return r.json()

@app.delete("/admin/topics/{topic_id}")
async def delete_topic(topic_id: str, admin=Depends(require_admin)):
    async with httpx.AsyncClient() as client:
        r = await client.delete(
            f"{SUPABASE_URL}/rest/v1/topics?id=eq.{topic_id}",
            headers=service_headers()
        )
    return {"message": "Topic deleted"}

@app.post("/admin/questions")
async def add_question(body: QuestionBody, admin=Depends(require_admin)):
    async with httpx.AsyncClient() as client:
        r = await client.post(
            f"{SUPABASE_URL}/rest/v1/questions",
            headers={**service_headers(), "Prefer": "return=representation"},
            json=body.dict()
        )
    return r.json()

@app.delete("/admin/questions/{question_id}")
async def delete_question(question_id: str, admin=Depends(require_admin)):
    async with httpx.AsyncClient() as client:
        r = await client.delete(
            f"{SUPABASE_URL}/rest/v1/questions?id=eq.{question_id}",
            headers=service_headers()
        )
    return {"message": "Deleted"}

@app.get("/admin/stats")
async def admin_stats(admin=Depends(require_admin)):
    async with httpx.AsyncClient() as client:
        users_r    = await client.get(f"{SUPABASE_URL}/rest/v1/profiles?select=id,role", headers=service_headers())
        courses_r  = await client.get(f"{SUPABASE_URL}/rest/v1/courses?select=id", headers=service_headers())
        questions_r= await client.get(f"{SUPABASE_URL}/rest/v1/questions?select=id", headers=service_headers())
        results_r  = await client.get(f"{SUPABASE_URL}/rest/v1/quiz_results?select=id,percentage", headers=service_headers())
        materials_r= await client.get(f"{SUPABASE_URL}/rest/v1/study_materials?select=id", headers=service_headers())

    users     = users_r.json()
    results   = results_r.json()
    students  = [u for u in users if u.get("role") == "student"]
    scores    = [r["percentage"] for r in results if r.get("percentage")]
    avg_score = round(sum(float(s) for s in scores) / len(scores), 1) if scores else 0

    return {
        "total_students": len(students),
        "total_courses": len(courses_r.json()),
        "total_questions": len(questions_r.json()),
        "total_quizzes_taken": len(results),
        "total_materials": len(materials_r.json()),
        "average_score": avg_score,
    }

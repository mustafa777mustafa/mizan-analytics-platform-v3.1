# أوامر تشغيل مشروع ميزان للتحليلات (Mizan Analytics — Run Commands)

> مسار المشروع الفعلي على الجهاز:
> `/media/mustafa/New Volume2/projects/ai-multi-agent-data-platform`

---

## 1. المتطلبات الأساسية (Prerequisites)

تأكد من إضافة `~/.local/bin` إلى `PATH` وتشغيل خدمة PostgreSQL 16 (على المنفذ `5432`):

```bash
export PATH="$HOME/.local/bin:$PATH"
```

---

## 2. تشغيل الخادم الخلفي (Backend — FastAPI on `:8000`)

### تطبيق ترحيلات قاعدة البيانات (عند الحاجة)
```bash
cd "/media/mustafa/New Volume2/projects/ai-multi-agent-data-platform/backend"
.venv/bin/python -m alembic upgrade head
```

### تشغيل خادم الـ API
```bash
cd "/media/mustafa/New Volume2/projects/ai-multi-agent-data-platform/backend"
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

- فحص الحالة (Health): `http://127.0.0.1:8000/api/v1/health`
- فحص الجاهزية (Readiness): `http://127.0.0.1:8000/api/v1/ready`
- توثيق الـ API (Swagger): `http://127.0.0.1:8000/docs`

---

## 3. تشغيل الواجهة الأمامية (Frontend — Vite on `:5173`)

افتح نافذة طرفية جديدة ونفّذ:

```bash
export PATH="$HOME/.local/bin:$PATH"
cd "/media/mustafa/New Volume2/projects/ai-multi-agent-data-platform/frontend"
npm run dev -- --host 127.0.0.1 --port 5173
```

- رابط التطبيق في المتصفح: `http://127.0.0.1:5173`

---

## 4. تشغيل الاختبارات والفحوصات (Tests & Verification)

### اختبارات الخادم الخلفي (Backend Pytest)
```bash
cd "/media/mustafa/New Volume2/projects/ai-multi-agent-data-platform/backend"
.venv/bin/python -m pytest -v
```

### فحوصات واختبارات الواجهة الأمامية (Frontend)
```bash
export PATH="$HOME/.local/bin:$PATH"
cd "/media/mustafa/New Volume2/projects/ai-multi-agent-data-platform/frontend"
npm run lint
npm test
npm run build
npm run test:e2e
```

---

## 5. التشغيل عبر Docker Compose (اختياري)

```bash
cd "/media/mustafa/New Volume2/projects/ai-multi-agent-data-platform"
docker compose up --build
```

وللإيقاف:
```bash
docker compose down
```

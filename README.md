# Flutter + Firebase / Supabase + local AI

Two Flutter apps built for a mobile development course:

| Folder | What it does |
|---|---|
| [`flutterproject-main firebase`](flutterproject-main%20firebase) | Register, log in and log out with **Firebase Authentication** |
| [`flutterproject-main supabase`](flutterproject-main%20supabase) | The same with **Supabase**, plus an AI chatbot, a smart map and an agent |

The AI runs on your own computer with [Ollama](https://ollama.com) and the `llama3.2` model.

## Features of the Supabase app

- **AI Chat**: upload the EMSI brochure (PDF) and ask questions about it. Answers show the pages they come from (RAG).
- **Smart Geo Assistant**: OpenStreetMap map with five demo places, your GPS position, straight-line distance, search in plain language, and directions in Google Maps.
- **Smart Agent**: ask anything. The LLM picks the right tool (brochure or places) and the app shows which one it chose.

## How it works

```text
Flutter app ──► FastAPI (port 8000) ──► Ollama (port 11434, llama3.2)
     │
     └──► Supabase (accounts)
```

For the Smart Agent, choosing a tool and running it are separate steps:

1. Flutter sends the question to `POST /agent`.
2. The LLM only returns a tool name: `rag_search`, `geo_search` or `none`.
3. The Python code checks that name, then calls `/chat` or `/geo-search` itself.
4. Flutter displays the tool, the answer, and the places or sources.

### API routes

| Route | Purpose |
|---|---|
| `GET /brochure` | Is a brochure loaded? |
| `POST /brochure` | Upload a PDF brochure |
| `POST /chat` | Ask a question about the brochure |
| `POST /geo-search` | Find places from a sentence |
| `POST /agent` | Let the LLM choose between the two |

With the backend running, you can try them at <http://127.0.0.1:8000/docs>.

## Requirements

- Flutter with Dart 3.13.5 or later
- Python 3 (developed with 3.13)
- [Ollama](https://ollama.com/download)
- A Firebase project and a Supabase project

## Setup

```powershell
git clone https://github.com/NAEL29/flutter2.git
cd flutter2
```

The key files are not in Git, so you need to create them.

### Firebase app

1. In the Firebase console, enable **Authentication > Email/Password**.
2. In `flutterproject-main firebase/lib`, copy `firebase_options.example.dart` to `firebase_options.dart` and fill in your values.
3. For Android, also put your `google-services.json` in `flutterproject-main firebase/android/app`.

### Supabase app

1. In `flutterproject-main supabase/lib`, copy `supabase_config.example.dart` to `supabase_config.dart` and fill in your project URL and **publishable** key (never the secret key).
2. In the Supabase SQL Editor, create the `profiles` table used at registration:

```sql
create table public.profiles (
  id uuid primary key references auth.users (id) on delete cascade,
  email text
);

alter table public.profiles enable row level security;

create policy "Read own profile" on public.profiles
  for select to authenticated using (auth.uid() = id);
create policy "Create own profile" on public.profiles
  for insert to authenticated with check (auth.uid() = id);
create policy "Update own profile" on public.profiles
  for update to authenticated using (auth.uid() = id) with check (auth.uid() = id);

grant select, insert, update on public.profiles to authenticated;
```

### AI backend

```powershell
ollama pull llama3.2
cd "flutterproject-main supabase/ollama_backend"
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

## Run

### Firebase app

```powershell
cd "flutterproject-main firebase"
flutter pub get
flutter run -d chrome
```

### Supabase app

Make sure Ollama is running, then use two terminals, both starting from the repository root.

Terminal 1, the backend:

```powershell
cd "flutterproject-main supabase/ollama_backend"
.venv\Scripts\python -m uvicorn main:app --host 0.0.0.0 --port 8000
```

Terminal 2, the app:

```powershell
cd "flutterproject-main supabase"
flutter pub get
flutter run -d chrome
```

The first time, open **AI Chat** and upload the brochure PDF. The chatbot and the Smart Agent need it to answer questions about EMSI.

### On an Android phone

Connect the phone to the same Wi-Fi as the computer, then put the computer's IP address (see `ipconfig`) in [`server_url.dart`](flutterproject-main%20supabase/lib/services/server_url.dart).

## Questions to try in Smart Agent

| Question | Expected tool |
|---|---|
| Quelles sont les filières présentées dans la brochure EMSI ? | `rag_search` |
| Trouve-moi une bibliothèque à proximité | `geo_search` |
| Trouve-moi une pharmacie à proximité. | `geo_search` (no place found: there is no pharmacy in the demo list) |

## Troubleshooting

| Problem | Likely cause |
|---|---|
| "Impossible de joindre le serveur FastAPI" | The backend isn't running on port 8000 |
| "Ollama indisponible" | Ollama is stopped, or `llama3.2` isn't installed |
| `Failed to fetch` when logging in | Free Supabase projects pause when unused: restore yours from the dashboard |
| `permission denied for table profiles` | The `grant` line of the SQL above wasn't run |

## Known limits

- `llama3.2` is a small model: answers can be incomplete, and the agent sometimes picks the wrong tool.
- The five places are demo data. They are listed in both `lib/models/place.dart` and `ollama_backend/geo_search.py`, so change both together.
- `flutterproject-main supabase/backend` is an earlier version of the backend. The app uses `ollama_backend`.

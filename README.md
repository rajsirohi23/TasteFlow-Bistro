# 🍽️ TasteFlow Bistro
### AI-Powered Restaurant Management & Multi-Agent Automation System

TasteFlow Bistro is an intelligent restaurant management platform designed to simplify restaurant operations through AI-powered agents, real-time order management, inventory tracking, and business analytics.

The system connects customers, kitchen staff, and restaurant owners through a unified platform, automating essential restaurant workflows and improving operational efficiency.

---

## 🚀 Key Features

### 1. Customer Ordering System
- Interactive digital restaurant menu.
- Add, remove, and manage items in the cart.
- Smooth and user-friendly ordering experience.
- AI-powered food recommendations.
- Voice-based interaction for a more accessible ordering experience.

### 2. AI Agent Console
- Centralized interface for monitoring AI agents.
- Multiple specialized agents for restaurant operations.
- Staff sign-in functionality.
- Owner insights and operational monitoring.
- Agent-based task automation.

### 3. Kitchen Management
- Real-time order monitoring.
- Organized kitchen order queue.
- Order status management:
  - Pending
  - Preparing
  - Ready
- Kitchen staff authentication using a PIN.

### 4. Inventory Management
- Track restaurant ingredients and available stock.
- Map menu items to their required ingredients.
- Automatically update ingredient consumption when orders are processed.
- Monitor low-stock ingredients.
- Support inventory-related decision-making.

### 5. Owner Dashboard & Analytics
- Restaurant performance overview.
- Sales and order insights.
- Popular and low-demand dishes.
- Date-range-based analytics.
- Menu availability monitoring.
- Dish performance history.
- Owner authentication using a PIN.

### 6. Multi-Agent AI Architecture
The platform is designed around specialized AI agents that handle different restaurant responsibilities, helping automate workflows and coordinate restaurant operations.

---

## 🖥️ Application Pages

Run the frontend locally and access the following pages:

| Page | Local URL | Authentication |
|---|---|---|
| Customer Menu & Cart | http://127.0.0.1:5500/index.html | Not required |
| Agent Console | http://127.0.0.1:5500/agents.html | Not required initially; click **Staff sign-in** for owner insights |
| Kitchen Dashboard | http://127.0.0.1:5500/kitchen.html | Kitchen PIN |
| Owner Dashboard | http://127.0.0.1:5500/owner.html | Owner PIN |

> **Note:** These are local development URLs. They work only when the frontend server is running on your machine.

---

## 🛠️ Technology Stack

### Frontend
- HTML5
- CSS3
- JavaScript

### Backend
- Python
- FastAPI
- REST APIs

### AI & Machine Learning
- Python-based AI components
- Multi-agent architecture
- Local LLM integration with Ollama (where configured)

### Database & Tools
- Database integration
- Git & GitHub
- Visual Studio Code
- Ollama

---

## ⚙️ Installation & Setup

### Prerequisites
Make sure you have installed:

- Python 3.10+
- Git
- Visual Studio Code
- A modern web browser

### 1. Clone the Repository

```bash
git clone https://github.com/rajsirohi23/TasteFlow-Bistro.git
cd TasteFlow-Bistro
```

### 2. Set Up the Backend

```bash
cd backend
python3 -m venv .venv
```

Activate the virtual environment:

**macOS / Linux**
```bash
source .venv/bin/activate
```

**Windows**
```bash
.venv\Scripts\activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

### 3. Configure Environment Variables

Create a `.env` file in the backend directory and configure the required settings.

Use the project's environment-variable template if one is provided. Do not commit passwords, API keys, or PINs to GitHub.

### 4. Start the Backend Server

From the backend directory:

```bash
uvicorn main:app --reload
```

Backend API:

```text
http://127.0.0.1:8000
```

Interactive API documentation:

```text
http://127.0.0.1:8000/docs
```

### 5. Start the Frontend

Open a new terminal and navigate to the frontend directory:

```bash
cd frontend
python3 -m http.server 5500
```

If your HTML files are in the project root instead of a `frontend` folder, run the command from the project root.

Open:

```text
http://127.0.0.1:5500/index.html
```

---

## 📂 Project Structure

```text
TasteFlow-Bistro/
│
├── backend/
│   ├── main.py
│   ├── requirements.txt
│   ├── .env
│   ├── routes/
│   ├── services/
│   ├── agents/
│   └── ...
│
├── frontend/
│   ├── index.html
│   ├── agents.html
│   ├── kitchen.html
│   ├── owner.html
│   ├── css/
│   └── js/
│
├── README.md
└── .gitignore
```

*The structure above is illustrative. Actual folders and filenames may vary depending on your repository.*

---

## 🔐 Security Notes

- Keep sensitive credentials in environment variables.
- Never upload `.env` files containing real credentials.
- Do not expose kitchen or owner PINs publicly.
- Validate and authorize sensitive backend operations.

---

## 🎯 Project Objective

The goal of TasteFlow Bistro is to demonstrate how AI agents, automation, and data-driven insights can work together to create a smarter restaurant management ecosystem.

It brings customer ordering, kitchen operations, inventory tracking, and owner analytics into one integrated platform.

---

## 👨‍💻 Developer

**Raj Sirohi**

B.Tech Computer Science & Engineering

**GitHub:** [@rajsirohi23](https://github.com/rajsirohi23)

**LinkedIn:** [Raj Sirohi](https://linkedin.com/in/raj-sirohi-64b330289/)

---

⭐ If you find this project interesting, consider giving the repository a star!

*Built with Python, AI, and a passion for solving real-world problems.*

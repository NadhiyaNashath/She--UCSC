
# SafeStep

### An AI-Powered Safety Intelligence Platform

SafeStep is an AI-powered safety platform designed to address women's safety concerns. It aims to transform incident reports and contextual information into actionable safety insights, helping users make more informed decisions about their personal safety and daily journeys.

By combining artificial intelligence, geospatial analysis, and community-driven incident reporting, SafeStep identifies potentially unsafe areas, detects incident patterns, and provides risk-aware route recommendations.


## Getting Started

### Backend Setup

**1. Navigate to the backend directory**

```bash
cd project
```

**2. Create a virtual environment**

```bash
python -m venv venv
```

**3. Activate the virtual environment**

```bash
source venv/bin/activate
```

**4. Install dependencies**

```bash
python -m pip install -r requirements.txt
```

**5. Start the development server**

```bash
python -m uvicorn main:app --reload
```

The backend will be available at:

- **API:** http://127.0.0.1:8000
- **API Documentation:** http://127.0.0.1:8000/docs
- **Health Check:** http://127.0.0.1:8000/health

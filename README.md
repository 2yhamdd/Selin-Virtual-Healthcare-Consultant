# Selin – Virtual Healthcare Consultant AI Agent

**An AI-powered healthcare assistant for patient intake, emergency screening, and appointment coordination.**

[GitHub Repository](https://github.com/2yhamdd/Selin-Virtual-Healthcare-Consultant)

## 1. Project Overview

Selin is an AI-powered virtual healthcare consultant designed to simplify the initial interaction between patients and healthcare providers.

Patients often struggle to identify the appropriate medical department, understand what information they need to provide, and navigate the process of requesting a medical consultation. Selin addresses this challenge through a conversational AI system that collects patient information, understands their needs, performs preliminary emergency screening, and coordinates the next steps.

The system acts as a first point of contact rather than a replacement for healthcare professionals. It gathers relevant information and creates coordination tickets for human staff to review and complete the appointment process.

## 2. Project Objectives

- Provide an interactive and user-friendly patient intake experience.
- Collect relevant patient information through natural conversation.
- Identify the patient's healthcare needs and organize the collected information.
- Detect potential emergency situations through rule-based screening.
- Maintain conversation context across interactions.
- Create coordination tickets for human staff.
- Support a structured workflow between patients and healthcare providers.

## 3. Key Features

### Conversational AI
- Interactive conversations with patients.
- Natural-language understanding and response generation.
- Context-aware follow-up questions.
- Structured patient information collection.

### Patient Intake
- Collects patient details and reported symptoms.
- Gathers relevant medical background.
- Organizes information to support the coordination process.

### Emergency Safety Screening
- Rule-based emergency detection.
- Supports English, Arabic, and Turkish emergency screening rules.
- Tracks whether reported symptoms are ongoing, resolved, or unknown.
- Tracks reported contact with emergency services or healthcare professionals.
- Maintains emergency escalation until authorized clinical or coordinator clearance is recorded.

### Session Management and Persistence
- Maintains conversation history.
- Supports session continuity.
- Stores relevant session information using SQLite.

### Appointment Coordination
- Collects appointment-related information and patient preferences.
- Creates coordination tickets for human staff.
- Supports human review and completion of appointment requests.

### REST API
- FastAPI backend.
- API endpoints for interacting with the agent.
- Swagger documentation through the OpenAPI interface.
- Health and readiness endpoints.

## 4. System Architecture

Selin follows an agent-based architecture using LangGraph to manage the conversational workflow.

The general workflow is:

1. The patient starts a conversation.
2. Selin receives and processes the patient's message.
3. The agent identifies the information required and determines the next action.
4. The system performs relevant patient intake and emergency safety checks.
5. Conversation context is maintained throughout the interaction.
6. When appointment coordination is required, the system creates a ticket.
7. Human staff review the ticket and complete the appointment process.

The system does not directly access or modify hospital appointment scheduling databases.

## 5. Technology Stack

| Technology | Purpose |
|---|---|
| Python | Main programming language |
| LangChain | LLM integration |
| LangGraph | Agent workflow and state management |
| FastAPI | Backend REST API |
| SQLite | Local session persistence |
| Pydantic | Data validation |
| Pytest | Automated testing |
| OpenAI API | Language model integration |

## 6. Project Structure

The project is organized into modules responsible for the agent workflow, API, safety screening, state management, and coordination.

Main components include:

- `graph.py` – Agent workflow and conversation logic.
- `state.py` – Agent state and conversation information.
- `safety.py` – Emergency screening and safety rules.
- `coordination/` – Coordination and ticket management functionality.
- `tests/` – Automated application tests.
- `tests_coordination/` – Coordination-related tests.
- `main.py` – Application entry point, where applicable.
- `test_openai.py` – Standalone OpenAI connectivity test.

## 7. Installation and Setup

### Requirements

- Python 3.11 or later.
- pip.
- An OpenAI API key.

### Clone the Repository

```bash
git clone https://github.com/2yhamdd/Selin-Virtual-Healthcare-Consultant.git
cd Selin-Virtual-Healthcare-Consultant
```

### Create a Virtual Environment

```bash
python -m venv .venv
```

Activate it:

**macOS / Linux**
```bash
source .venv/bin/activate
```

**Windows**
```bash
.venv\Scripts\activate
```

### Install Dependencies

```bash
pip install -r requirements.txt
```

### Environment Configuration

Create a `.env` file in the project root and configure the required environment variables.

Example:

```env
OPENAI_API_KEY=your_openai_api_key
```

Use the actual variable names required by the project configuration. Never commit API keys, passwords, or other credentials to GitHub.

## 8. Running the Application

Start the FastAPI server using the project's configured application entry point.

For example, if the application entry point is `main.py`:

```bash
uvicorn main:app --reload
```

Once the server is running, the API can be accessed locally.

- API: `http://127.0.0.1:8000`
- Swagger documentation: `http://127.0.0.1:8000/docs`
- OpenAPI schema: `http://127.0.0.1:8000/openapi.json`

## 9. Testing

The project includes automated tests for the agent workflow, safety screening, and coordination functionality.

Run the main test suites:

```bash
pytest -q tests tests_coordination
```

Run API-specific tests:

```bash
pytest -q tests/test_api.py
```

The combined automated test suite has successfully completed with **181 passing tests** in the development environment.

A separate live OpenAI connectivity test may require a valid API key and internet access.

## 10. Safety, Privacy, and Limitations

Selin is designed as a healthcare intake and coordination assistant. It is not a medical diagnostic system and does not replace doctors, emergency services, or clinical decision-making.

Important limitations:

- Emergency screening is rule-based and should not be considered a complete medical assessment.
- Patients must contact emergency services when they experience a medical emergency.
- Emergency clearance must come from an authorized clinician or coordinator workflow.
- Appointment requests require human staff review and completion.
- The current implementation is a development project and has not been deployed as a production healthcare service.
- Production use would require additional security, privacy, compliance, and infrastructure measures.

## 11. Future Development

Potential future improvements include:

- WhatsApp Business API integration.
- Patient document and medical report attachment handling.
- Coordinator dashboard for reviewing and managing tickets.
- Authorized coordinator workflows for emergency clearance.
- Integration with hospital appointment systems through approved interfaces.
- Enhanced multilingual capabilities.
- Production deployment and additional security measures.

## 12. Academic Project Information

**Course:** Introduction to Agent AI  
**Project:** Selin – Virtual Healthcare Consultant AI Agent  
**Student:** Alaeham Aldandashe  
**Student ID:** 220209962  
**University:** Üsküdar University  
**Submission Date:** December 2026

## 13. Repository

GitHub: https://github.com/2yhamdd/Selin-Virtual-Healthcare-Consultant

---

**Selin – Making Healthcare Access More Organized Through AI.**

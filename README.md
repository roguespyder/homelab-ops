# RogueSpyder Ops

A centralized infrastructure operations center for monitoring,
visualizing, and analyzing homelab services.

## Objectives

- Kubernetes cluster observability
- Infrastructure health monitoring
- Network device monitoring
- Application availability monitoring
- Prometheus metrics visualization
- AI-assisted infrastructure diagnostics
- Automated container builds
- Kubernetes-native deployment
- GitOps-driven application delivery

## Architecture

| Component | Technology |
|-----------|------------|
| Frontend | React, TypeScript, Vite |
| Backend | Python, FastAPI |
| Metrics | Prometheus |
| Orchestration | Kubernetes / K3s |
| Containerization | Docker |
| CI/CD | GitHub Actions |
| Registry | GitHub Container Registry |
| GitOps | Rancher Fleet |
| Deployment | Helm |

## Development

### Backend

    cd backend
    source .venv/bin/activate
    uvicorn app.main:app --reload

### Frontend

    cd frontend
    npm install
    npm run dev

### Tests

    cd backend
    .venv/bin/python -m pytest -v

## Project Status

Initial development — version 0.1.0.

## Documentation

- [Development environment](docs/development.md)
- [Installation and deployment](docs/installation.md)

# hetznas
Automated Cloud NAS deployment on Hetzner Cloud. Easily spin up a fully configured personal cloud NAS instance with Jellyfin, ARR stack, Immich, Matrix, and more — all deployed automatically via Hetzner Cloud API and Python CI/CD workflows.

## Prerequirements:
1. Registration in Hetzer
1. Hetzer API token
1. Add own ssh-key

## Steps:
### 1. Clone and setup
```
git clone git@github.com:sergunik/hetznas.git && cd hetznas
```

### 2. Copy .env from example and configure environment
```
cp .env.example .env
```
### 3. Edit .env with your values

### 4. Do this if you haven't Python locally
```
docker compose up -d --build && docker compose exec deployer bash
```

### 5. Install dependencies
```
pip install -r requirements.txt
```

### 6. Make scripts executable
```
chmod +x scripts/*.sh
```

### 7. Deploy
```
python deploy.py
```
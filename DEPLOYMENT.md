# Deployment Instructions - AgentForge AI

**Version:** 3.0.0  
**Date:** June 13, 2026

---

## Table of Contents

- [Prerequisites](#prerequisites)
- [Local Deployment](#local-deployment)
- [Docker Deployment](#docker-deployment)
- [Docker Compose Deployment](#docker-compose-deployment)
- [Cloud Deployment](#cloud-deployment)
- [Environment Configuration](#environment-configuration)
- [Troubleshooting](#troubleshooting)
- [Monitoring](#monitoring)
- [Maintenance](#maintenance)

---

## Prerequisites

### System Requirements

**Minimum:**
- CPU: 1 core
- RAM: 2GB
- Storage: 10GB
- Python: 3.8+

**Recommended:**
- CPU: 2 cores
- RAM: 4GB
- Storage: 20GB
- Python: 3.11

### Required Software

- Python 3.8 or higher
- pip (Python package manager)
- Git
- Docker (optional, for containerized deployment)
- Docker Compose (optional, for containerized deployment)

### Required Accounts

- OpenAI API account with API key
- GitHub account (for GitHub Actions, optional)
- Cloud provider account (for cloud deployment, optional)

---

## Local Deployment

### Step 1: Clone Repository

```bash
git clone https://github.com/itsananytripathi/AgentForge-AI.git
cd AgentForge-AI
```

### Step 2: Create Virtual Environment

```bash
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

### Step 3: Install Dependencies

```bash
pip install --upgrade pip
pip install -r requirements.txt
```

### Step 4: Configure Environment

```bash
cp env.example .env
```

Edit `.env` file and add your OpenAI API key:
```
OPENAI_API_KEY=your_openai_api_key_here
```

### Step 5: Run Application

```bash
streamlit run app.py
```

The application will be available at `http://localhost:8501`

### Step 6: Verify Deployment

1. Open browser to `http://localhost:8501`
2. Verify the application loads
3. Test a simple workflow
4. Check dashboard functionality

---

## Docker Deployment

### Step 1: Build Docker Image

```bash
docker build -t agentforge-ai:latest .
```

### Step 2: Run Docker Container

```bash
docker run -d \
  -p 8501:8501 \
  -e OPENAI_API_KEY=your_openai_api_key_here \
  -v $(pwd)/logs:/app/logs \
  --name agentforge-ai \
  agentforge-ai:latest
```

### Step 3: Verify Deployment

```bash
# Check container status
docker ps

# View logs
docker logs agentforge-ai

# Check health
docker inspect agentforge-ai | grep -A 10 Health
```

### Step 4: Access Application

Open browser to `http://localhost:8501`

### Docker Commands

```bash
# Stop container
docker stop agentforge-ai

# Start container
docker start agentforge-ai

# Remove container
docker rm agentforge-ai

# View logs
docker logs -f agentforge-ai

# Execute command in container
docker exec -it agentforge-ai bash
```

---

## Docker Compose Deployment

### Step 1: Configure Environment

```bash
cp env.example .env
```

Edit `.env` file:
```
OPENAI_API_KEY=your_openai_api_key_here
```

### Step 2: Start Services

```bash
docker-compose up -d
```

### Step 3: Verify Deployment

```bash
# Check services status
docker-compose ps

# View logs
docker-compose logs -f

# Check health
docker-compose ps
```

### Step 4: Access Application

Open browser to `http://localhost:8501`

### Docker Compose Commands

```bash
# Stop services
docker-compose down

# Stop services and remove volumes
docker-compose down -v

# Restart services
docker-compose restart

# View logs
docker-compose logs -f agentforge-ai

# Rebuild services
docker-compose up -d --build
```

---

## Cloud Deployment

### AWS ECS Deployment

#### Prerequisites
- AWS account
- ECS cluster created
- ECR repository created
- IAM roles configured

#### Step 1: Push to ECR

```bash
# Login to ECR
aws ecr get-login-password --region us-east-1 | docker login --username AWS --password-stdin your-account.dkr.ecr.us-east-1.amazonaws.com

# Tag image
docker tag agentforge-ai:latest your-account.dkr.ecr.us-east-1.amazonaws.com/agentforge-ai:latest

# Push image
docker push your-account.dkr.ecr.us-east-1.amazonaws.com/agentforge-ai:latest
```

#### Step 2: Create ECS Task Definition

```json
{
  "family": "agentforge-ai",
  "containerDefinitions": [
    {
      "name": "agentforge-ai",
      "image": "your-account.dkr.ecr.us-east-1.amazonaws.com/agentforge-ai:latest",
      "portMappings": [
        {
          "containerPort": 8501,
          "protocol": "tcp"
        }
      ],
      "environment": [
        {
          "name": "OPENAI_API_KEY",
          "value": "your_openai_api_key"
        }
      ],
      "memory": 2048,
      "cpu": 512
    }
  ],
  "requiresCompatibilities": ["FARGATE"],
  "networkMode": "awsvpc",
  "memory": "2048",
  "cpu": "512"
}
```

#### Step 3: Deploy Service

```bash
aws ecs create-service \
  --cluster your-cluster \
  --service-name agentforge-ai \
  --task-definition agentforge-ai \
  --desired-count 1 \
  --launch-type FARGATE \
  --network-configuration "awsvpcConfiguration={subnets=[subnet-12345],securityGroups=[sg-12345],assignPublicIp=ENABLED}"
```

### Google Cloud Run Deployment

#### Step 1: Build and Tag Image

```bash
docker build -t agentforge-ai .
docker tag agentforge-ai gcr.io/your-project/agentforge-ai
```

#### Step 2: Push to GCR

```bash
gcloud auth configure-docker
docker push gcr.io/your-project/agentforge-ai
```

#### Step 3: Deploy to Cloud Run

```bash
gcloud run deploy agentforge-ai \
  --image gcr.io/your-project/agentforge-ai \
  --platform managed \
  --region us-central1 \
  --allow-unauthenticated \
  --set-env-vars OPENAI_API_KEY=your_openai_api_key
```

### Azure Container Instances Deployment

#### Step 1: Build and Tag Image

```bash
docker build -t agentforge-ai .
docker tag agentforge-ai your-registry.azurecr.io/agentforge-ai
```

#### Step 2: Push to ACR

```bash
az acr login --name your-registry
docker push your-registry.azurecr.io/agentforge-ai
```

#### Step 3: Deploy to ACI

```bash
az container create \
  --resource-group your-resource-group \
  --name agentforge-ai \
  --image your-registry.azurecr.io/agentforge-ai \
  --environment-variables OPENAI_API_KEY=your_openai_api_key \
  --ports 8501 \
  --dns-name-label agentforge-ai-unique
```

---

## Environment Configuration

### Environment Variables

| Variable | Required | Description | Example |
|----------|----------|-------------|---------|
| `OPENAI_API_KEY` | Yes | OpenAI API key for GPT-4o | `sk-...` |
| `GITHUB_API_TOKEN` | No | GitHub API token for GitHub tool | `ghp_...` |
| `AGENTFORGE_DB_PATH` | No | SQLite database file path | `data/agentforge.db` |
| `AGENTFORGE_SESSION_SECRET` | Recommended | Pepper for session token hashing | `random-secret-string` |
| `AGENTFORGE_ADMIN_USERNAME` | Optional | Initial admin username for headless setup | `admin_user` |
| `AGENTFORGE_ADMIN_PASSWORD` | Optional | Initial admin password (min 8 chars) | `StrongPass!123` |

### Configuration Files

**`.env`**
```
OPENAI_API_KEY=your_openai_api_key_here
GITHUB_API_TOKEN=your_github_token_here
AGENTFORGE_DB_PATH=data/agentforge.db
AGENTFORGE_SESSION_SECRET=change-this-to-a-random-secret
```

**`requirements.txt`**
```
openai>=1.0.0
streamlit>=1.28.0
loguru>=0.7.0
python-dotenv>=1.0.0
requests>=2.31.0
bcrypt>=4.0.0
```

---

## Troubleshooting

### Common Issues

#### Application Won't Start

**Symptoms:** Streamlit fails to start or crashes immediately

**Solutions:**
1. Check Python version (must be 3.8+)
2. Verify all dependencies installed: `pip install -r requirements.txt`
3. Check environment variables are set
4. Review logs: `tail -f logs/multi_agent_system.log`

#### API Key Errors

**Symptoms:** OpenAI API authentication errors

**Solutions:**
1. Verify API key is correct
2. Check API key has necessary permissions
3. Ensure API key is set in environment variables
4. Check OpenAI API status

#### Docker Build Fails

**Symptoms:** Docker build fails with errors

**Solutions:**
1. Check Docker is running: `docker ps`
2. Verify Dockerfile syntax
3. Check for network issues
4. Clear Docker cache: `docker system prune -a`

#### Port Already in Use

**Symptoms:** Port 8501 already in use

**Solutions:**
1. Stop conflicting service
2. Use different port: `streamlit run app.py --server.port 8502`
3. Kill process using port: `lsof -ti:8501 | xargs kill`

#### Memory Issues

**Symptoms:** Out of memory errors

**Solutions:**
1. Increase system memory
2. Reduce conversation memory limit
3. Clear completed tasks
4. Restart application

### Debug Mode

Enable debug mode for detailed error messages:

```bash
streamlit run app.py --logger.level=debug
```

### Log Location

**Local Deployment:** `logs/multi_agent_system.log`

**Docker Deployment:** `docker logs agentforge-ai`

**Docker Compose:** `docker-compose logs agentforge-ai`

---

## Monitoring

### Application Logs

**View Logs:**
```bash
# Local
tail -f logs/multi_agent_system.log

# Docker
docker logs -f agentforge-ai

# Docker Compose
docker-compose logs -f
```

### Health Checks

**Local:**
```bash
curl http://localhost:8501/_stcore/health
```

**Docker:**
```bash
docker inspect agentforge-ai | grep -A 10 Health
```

### Performance Monitoring

Monitor the following metrics:
- Agent execution time
- Memory usage
- API call latency
- Workflow success rate

---

## Maintenance

### Updates

**Update Dependencies:**
```bash
pip install --upgrade -r requirements.txt
```

**Rebuild Docker Image:**
```bash
docker build -t agentforge-ai:latest .
```

### Backup

**Backup Configuration:**
```bash
cp .env .env.backup
```

**Backup Logs:**
```bash
tar -czf logs-backup-$(date +%Y%m%d).tar.gz logs/
```

### Cleanup

**Clean Docker:**
```bash
docker system prune -a
```

**Clean Logs:**
```bash
rm logs/multi_agent_system.log
```

### Security Updates

**Rotate API Keys:**
1. Generate new API key in OpenAI dashboard
2. Update `.env` file
3. Restart application

**Update Dependencies:**
```bash
pip install --upgrade pip
pip install --upgrade -r requirements.txt
```

---

## Scaling Considerations

### Horizontal Scaling

For high-traffic deployments, consider:
- Load balancer (nginx, AWS ALB)
- Multiple container instances
- Shared storage (Redis, database)

### Vertical Scaling

Increase resources:
- CPU cores
- RAM
- Storage

### Performance Optimization

- Enable caching
- Optimize memory usage
- Implement connection pooling
- Use CDN for static assets

---

## Security Best Practices

1. **Never commit `.env` file** to version control
2. **Rotate API keys** regularly
3. **Use HTTPS** in production
4. **Implement rate limiting**
5. **Enable audit logging**
6. **Regular security scans**
7. **Keep dependencies updated**
8. **Use secrets management** in production (AWS Secrets Manager, etc.)

---

## Support

### Documentation

- [README](README.md)
- [System Design](SYSTEM_DESIGN.md)
- [Project Roadmap](PROJECT_ROADMAP.md)

### Issues

Report issues at: [GitHub Issues](https://github.com/itsananytripathi/AgentForge-AI/issues)

### Ownership & Contact

- **Project Owner, Lead Developer & Maintainer:** Anany Tripathi ([https://github.com/itsananytripathi](https://github.com/itsananytripathi))
- **Email:** [anany.tripathivns@gmail.com](mailto:anany.tripathivns@gmail.com)
- **Repository:** [https://github.com/itsananytripathi/AgentForge-AI](https://github.com/itsananytripathi/AgentForge-AI)
- **Inherited Component Notices:** [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)

---

**Last Updated:** June 13, 2026  
**Version:** 3.0.0

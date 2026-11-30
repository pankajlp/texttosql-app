# TextToSQL

A small Gen AI app: ask a question in plain English, an LLM writes a SQL query,
the app runs it **read-only** against a SQLite database and shows the result.

It's built to be a hands-on way to learn the **Docker → AWS** path. It runs with
zero API keys (offline demo mode) so you can focus on the build/ship workflow,
then plug in a real LLM whenever you want.

```
Browser (HTML/JS)  ──►  FastAPI  ──►  LLM (NL → SQL)
                             │
                             └──►  SQLite (read-only SELECT) ──► results
```

## Stack
- **FastAPI + Uvicorn** — API and static UI
- **SQLite** — sample `customers` / `products` / `orders` data, seeded on first run
- **OpenAI-compatible LLM** — works with OpenAI, DeepSeek, Groq, Ollama, etc.
- **Docker** — one container, ready for AWS

## Safety
Generated SQL is validated before running: a single `SELECT`/`WITH` only, no
stacked statements, and `INSERT/UPDATE/DELETE/DROP/ALTER/PRAGMA/...` are rejected
(`app/db.py:is_safe_select`). This is a guardrail, not a substitute for a real
read-only DB user in production.

---

## 1. Run locally with Docker

```bash
cd texttosql
docker compose up --build
```

Open http://localhost:8000. With no API key it answers in **demo mode** using a
tiny rule-based generator — enough to prove the container works.

Use a real LLM by creating a `.env` (see `.env.example`):

```bash
cp .env.example .env
# edit .env, then:
docker compose up --build
```

Run without compose:

```bash
docker build -t texttosql .
docker run -p 8000:8000 -e OPENAI_API_KEY=sk-... -v texttosql-data:/data texttosql
```

---

## 2. Deploy to AWS

Two common paths. **App Runner** is the fastest way to get a container URL;
**ECS Fargate** is the more "real" production setup. Both start by pushing the
image to **ECR** (Elastic Container Registry).

Set some variables first:

```bash
export AWS_REGION=eu-north-1
export AWS_ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
export REPO=texttosql
export IMAGE=$AWS_ACCOUNT_ID.dkr.ecr.$AWS_REGION.amazonaws.com/$REPO:latest
```

### Push the image to ECR

```bash
# 1. Create the repository (once)
aws ecr create-repository --repository-name $REPO --region $AWS_REGION

# 2. Log Docker in to ECR
aws ecr get-login-password --region $AWS_REGION \
  | docker login --username AWS --password-stdin \
    $AWS_ACCOUNT_ID.dkr.ecr.$AWS_REGION.amazonaws.com

# 3. Build for the cloud platform (important on Apple Silicon / ARM laptops)
docker build --platform linux/amd64 -t $IMAGE .

# 4. Push
docker push $IMAGE
```

### Option A — AWS App Runner (simplest)

App Runner takes an ECR image and gives you an HTTPS URL, autoscaling, and
health checks with almost no infra to manage.

1. AWS Console → **App Runner** → *Create service*.
2. Source: **Container registry** → **Amazon ECR** → browse to your `texttosql:latest` image.
3. Deployment: **Manual** (or Automatic to redeploy on every push).
4. Service settings:
   - **Port**: `8000`
   - **Health check path**: `/health`
   - **Environment variables**: add `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `MODEL`
     if you want a real LLM. (For secrets, wire them from AWS Secrets Manager.)
5. Create — in a few minutes you get a public `*.awsapprunner.com` URL.

> Note: App Runner's filesystem is ephemeral. The SQLite DB re-seeds on each new
> instance, which is fine for this demo. For durable data, move to a managed DB
> (see below).

### Option B — ECS Fargate (more production-like)

Use this when you want a load balancer, VPC networking, and fine-grained scaling.

1. Create an **ECS cluster** (Fargate).
2. Create a **Task Definition**: container image = your ECR `$IMAGE`, port `8000`,
   add env vars, and give the task a log group so stdout goes to **CloudWatch Logs**.
3. Create a **Service** behind an **Application Load Balancer**; point the target
   group health check at `/health`.
4. Open the ALB's port 80/443 in its security group.

The AWS Console's "Deploy to ECS" wizard walks through all four. The Docker
image you built needs no changes.

### Making the database durable
SQLite in a container is great for learning but resets when the container is
replaced. When you're ready for persistent, shared data, swap `app/db.py` to
talk to **Amazon RDS** (Postgres/MySQL) or **Aurora Serverless**, and pass the
connection string as an environment variable — the LLM prompt and safety checks
stay the same.

---

## 3. CI/CD: auto-push to ECR with GitHub Actions

`.github/workflows/deploy-ecr.yml` builds the image and pushes it to ECR on every
push to `main`. It uses **OIDC** — GitHub authenticates to AWS with a short-lived
token, so there are **no long-lived access keys** stored in the repo.

One-time AWS setup:

**1. Add GitHub as an OIDC identity provider** (once per AWS account):

```bash
aws iam create-open-id-connect-provider \
  --url https://token.actions.githubusercontent.com \
  --client-id-list sts.amazonaws.com \
  --thumbprint-list 6938fd4d98bab03faadb97b34396831e3780aea1
```

**2. Create a role the workflow can assume.** Save this trust policy as
`trust.json` (replace `ACCOUNT_ID` and `pankajlp/texttosql` with your repo):

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Principal": { "Federated": "arn:aws:iam::ACCOUNT_ID:oidc-provider/token.actions.githubusercontent.com" },
    "Action": "sts:AssumeRoleWithWebIdentity",
    "Condition": {
      "StringEquals": { "token.actions.githubusercontent.com:aud": "sts.amazonaws.com" },
      "StringLike": { "token.actions.githubusercontent.com:sub": "repo:pankajlp/texttosql:*" }
    }
  }]
}
```

```bash
aws iam create-role --role-name texttosql-gha --assume-role-policy-document file://trust.json
aws iam attach-role-policy --role-name texttosql-gha \
  --policy-arn arn:aws:iam::aws:policy/AmazonEC2ContainerRegistryPowerUser
```

**3. Add the role ARN to GitHub** → repo *Settings → Secrets and variables →
Actions → New repository secret*:
- `AWS_ROLE_ARN` = `arn:aws:iam::ACCOUNT_ID:role/texttosql-gha`

Then edit `AWS_REGION` / `ECR_REPOSITORY` at the top of the workflow if needed and
push to `main`. Each run tags the image with the commit SHA and `latest`.

### Auto-deploy to App Runner from the workflow

The workflow's last step calls `aws apprunner start-deployment` to roll out the
new image. It runs only if you set the service ARN, so it's safe to leave off.

**a. Add a second GitHub secret:**
- `APP_RUNNER_SERVICE_ARN` = the ARN from your App Runner service (Console →
  App Runner → your service, or `aws apprunner list-services`).

**b. Let the role start deployments** — the ECR policy above doesn't cover App
Runner, so attach an inline permission:

```bash
aws iam put-role-policy --role-name texttosql-gha \
  --policy-name AppRunnerDeploy \
  --policy-document '{
    "Version": "2012-10-17",
    "Statement": [{
      "Effect": "Allow",
      "Action": ["apprunner:StartDeployment", "apprunner:DescribeService"],
      "Resource": "*"
    }]
  }'
```

Now a push to `main` builds → pushes to ECR → triggers an App Runner rollout.

> Alternative: instead of this step, set App Runner's own deployment trigger to
> **Automatic** and it redeploys whenever `:latest` changes. Leaving
> `APP_RUNNER_SERVICE_ARN` unset makes the workflow skip its deploy step so the
> two don't fight.

---

## Project layout
```
texttosql/
├── app/
│   ├── main.py        # FastAPI routes: / , /api/query , /health
│   ├── llm.py         # NL → SQL (LLM + offline demo fallback)
│   └── db.py          # SQLite seed, schema introspection, safe SELECT
├── static/index.html  # single-page UI
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── .env.example
└── README.md
```

## API
`POST /api/query` → `{ "question": "..." }` returns
`{ sql, mode, columns, rows }` (or `{ error }`). `GET /health`, `GET /api/schema`.

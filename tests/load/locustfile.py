"""Light load test of the public demo (TASKS J13): real logins, real questions, real Azure calls.

    EKI_DEMO_PASSWORD_IT=... EKI_DEMO_PASSWORD_RH=... EKI_DEMO_PASSWORD_ADMIN=... \\
    locust -f tests/load/locustfile.py --host https://<demo> --headless -u 4 -r 0.5 -t 2m \\
        --csv docs/evidence/load/locust --html docs/evidence/load/locust.html

Each user takes a role (it, rh, admin, it, ...), signs in once and asks golden-set questions of
that role every 8-15 s. Four users stay under every limit, so a 429 here is a finding, not noise:
30 questions/min per user (API), 60 API calls/min and 10 logins/min per IP (nginx).
Cost: ~30-40 answers in 2 minutes, about 0.03 USD of Azure OpenAI tokens (production config).
The passwords are read from the environment and never logged.
"""

import csv
import itertools
import os
import random
from pathlib import Path

from locust import HttpUser, between, task

GOLDEN_SET = Path(__file__).resolve().parents[2] / "evaluation" / "golden_set.csv"
ROLES = itertools.cycle(["it", "rh", "admin"])


def questions_by_role() -> dict[str, list[str]]:
    by_role: dict[str, list[str]] = {}
    with GOLDEN_SET.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            by_role.setdefault(row["role"], []).append(row["question"])
    return by_role


QUESTIONS = questions_by_role()


class DemoUser(HttpUser):
    wait_time = between(8, 15)

    def on_start(self) -> None:
        self.role = next(ROLES)
        password = os.environ[f"EKI_DEMO_PASSWORD_{self.role.upper()}"]
        with self.client.post(
            "/auth/login",
            json={"username": self.role, "password": password},
            name="/auth/login",
            catch_response=True,
        ) as response:
            if response.status_code != 200:
                response.failure(f"login {self.role}: HTTP {response.status_code}")
                self.token = None
                return
            self.token = response.json()["access_token"]

    @task(10)
    def ask(self) -> None:
        if not self.token:
            return
        question = random.choice(QUESTIONS[self.role])
        with self.client.post(
            "/api/query",
            json={"question": question},
            headers={"Authorization": f"Bearer {self.token}"},
            name=f"/api/query [{self.role}]",
            catch_response=True,
        ) as response:
            if response.status_code != 200:
                response.failure(f"HTTP {response.status_code}")
            elif "abstained" not in response.json():
                response.failure("not an Answer payload")

    @task(1)
    def ready(self) -> None:
        self.client.get("/health/ready", name="/health/ready")

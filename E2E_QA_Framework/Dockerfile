# Playwright base image ships Python, all three browsers and their OS dependencies.
# Keep the tag in sync with the playwright version in requirements.txt.
FROM mcr.microsoft.com/playwright/python:v1.49.1-noble

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HEADLESS=true

WORKDIR /framework

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY --chown=pwuser:pwuser . .
RUN pip install --no-deps -e .

# Non-root execution (pwuser is provided by the Playwright image).
USER pwuser

# Runs a project's suite: docker run <image> projects/<name> -m api
ENTRYPOINT ["python", "-m", "pytest"]
CMD ["projects/saucedemo", "-m", "not database and not integration and not e2e", "-n", "auto"]

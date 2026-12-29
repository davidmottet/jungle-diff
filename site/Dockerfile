# Image du site. À construire depuis la racine du dépôt : docker build -f site/Dockerfile .
FROM python:3.13.18-slim@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 MALLOC_ARENA_MAX=2

FROM base AS build
RUN python -m venv --without-pip /venv
COPY site/requirements.txt /tmp/requirements.txt
RUN pip --python /venv/bin/python install --only-binary :all: --require-hashes -r /tmp/requirements.txt
WORKDIR /app
COPY site/manage.py site/gunicorn.conf.py ./
COPY site/config config
COPY site/parties parties
COPY site/static static
COPY site/scripts/start.sh site/scripts/migrate.sh site/scripts/healthcheck.py scripts/
# Du code de l'appli, seulement ce qui met en forme et résume : ni capture, ni reconnaissance d'images.
COPY jungledebrief/__init__.py jungledebrief/brief.py jungledebrief/buildings.py jungledebrief/duo.py jungledebrief/economy.py \
     jungledebrief/geo.py jungledebrief/jungle.py jungledebrief/lineup.py jungledebrief/retention.py jungledebrief/rules.py \
     jungledebrief/scoreboard.py jungledebrief/settings.py jungledebrief/story.py jungledebrief/structures.py \
     jungledebrief/style.py jungledebrief/
COPY jungledebrief/data/camps.json jungledebrief/data/profils.json jungledebrief/data/
COPY jungledebrief/web jungledebrief/web
RUN JD_ENV=local /venv/bin/python manage.py collectstatic --noinput --ignore index.html \
    && /venv/bin/python -m compileall -q /app /venv/lib

FROM base AS tests
COPY --from=build /venv /venv
COPY --from=build /app /app
WORKDIR /app
USER 10001:10001
CMD ["/venv/bin/python", "manage.py", "test", "--noinput"]

FROM base AS site
# pip n'a plus rien à faire dans l'image finale.
RUN rm -rf /usr/local/lib/python3.13/site-packages/pip* /usr/local/lib/python3.13/ensurepip /usr/local/bin/pip*
COPY --from=build /venv /venv
COPY --from=build /app /app
RUN rm -rf /app/parties/tests
WORKDIR /app
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD ["/venv/bin/python", "scripts/healthcheck.py"]
CMD ["sh", "scripts/start.sh"]

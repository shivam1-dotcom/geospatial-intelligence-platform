ARG API_IMAGE=geomind-api:local
ARG DASHBOARD_IMAGE=geomind-frontend:local
FROM ${DASHBOARD_IMAGE} AS dashboard
FROM ${API_IMAGE} AS service
ARG REVISION
LABEL org.opencontainers.image.revision=$REVISION
ENV GEOMIND_GIT_REVISION=$REVISION GEOMIND_JOB_MODE=disabled GEOMIND_REQUIRE_AUTH=true
COPY --from=dashboard /usr/share/nginx/html/ /app/frontend/out/
COPY candidate.py /app/infra/gcp/candidate.py
RUN python -c 'import os,re,sys; sys.exit(0 if re.fullmatch("[0-9a-f]{40}",os.environ["GEOMIND_GIT_REVISION"]) else 1)'
USER geomind
EXPOSE 8080
CMD ["python", "-m", "geomind.cli", "serve", "--host", "0.0.0.0", "--port", "8080"]

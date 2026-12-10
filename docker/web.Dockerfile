# Web arayuzu: TradingAgents imaji uzerine fastapi + uvicorn eklenir (docker-compose: additional_contexts.base).
FROM base
USER root
COPY web/requirements.txt /tmp/web-requirements.txt
RUN pip install --no-cache-dir -r /tmp/web-requirements.txt && rm /tmp/web-requirements.txt
COPY web/app /opt/web/app
ENV PYTHONPATH=/opt/web
USER appuser
WORKDIR /home/appuser/app
EXPOSE 8080
ENTRYPOINT ["python", "-m", "app.server"]

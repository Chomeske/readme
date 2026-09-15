FROM python:3.11-slim

WORKDIR /code

# Не запускаем сервис от root — если в зависимостях найдут RCE, атакующий
# получит непривилегированного пользователя, а не весь контейнер
RUN useradd --create-home --uid 10001 appuser

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
RUN mkdir -p /code/data && chown -R appuser:appuser /code

USER appuser

# Render (и большинство PaaS) передают порт через $PORT. Захардкоженный порт —
# частая причина «сервис поднялся, но платформа его не видит». По умолчанию 8000.
ENV PORT=8000
EXPOSE 8000

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]

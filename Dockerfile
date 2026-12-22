FROM python:3.12-slim
WORKDIR /app
COPY relay.py adapters.py ./
RUN mkdir /data && chown 10001 /data
USER 10001
VOLUME /data
ENTRYPOINT ["python","relay.py","--db","/data/relay.db"]
CMD ["demo"]

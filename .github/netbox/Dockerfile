# NetBox with this plugin and ictdesign installed, for the integration workflow only.
ARG NETBOX_TAG=v4.7.7
FROM netboxcommunity/netbox:${NETBOX_TAG}
COPY dist /src/dist
RUN uv pip install --python /opt/netbox/venv/bin/python --no-index --no-deps /src/dist/*.whl
COPY plugins.py /etc/netbox/config/plugins.py

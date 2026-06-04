#!/bin/bash
pip install --disable-pip-version-check -r requirements.txt || pip install --disable-pip-version-check fastapi uvicorn requests urllib3 pydantic
python app.py

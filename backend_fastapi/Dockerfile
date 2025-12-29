FROM public.ecr.aws/lambda/python:3.11

# Install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy app
# COPY . .
COPY app ./app
RUN chmod -R a+rX /var/task/app

# Lambda entrypoint (Mangum handler)
CMD ["app.main.handler"]
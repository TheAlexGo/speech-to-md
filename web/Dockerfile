# Node 20 + dev инструменты
FROM node:20-alpine

WORKDIR /app

# Оптимизация кэша слоёв
COPY package.json package-lock.json* ./
RUN npm ci

# Остальной код монтируется томом; оставим пустой копи для монореп без lock
# COPY . .

ENV PORT=3000
EXPOSE 3000

# dev-режим с HMR
CMD ["npm", "run", "dev"]

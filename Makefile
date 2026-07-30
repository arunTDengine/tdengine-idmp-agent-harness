.PHONY: init doctor tick daemon coverage status reset docker-build docker-up docker-down

init:
	./run.sh init

doctor:
	./run.sh doctor

tick:
	./run.sh tick

daemon:
	./run.sh daemon

coverage:
	./run.sh coverage

status:
	./run.sh status

reset:
	./run.sh reset

docker-build:
	docker compose build

docker-up:
	docker compose up -d --build

docker-down:
	docker compose down

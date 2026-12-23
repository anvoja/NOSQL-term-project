# Skripty

Sem uložte inicializační skripty (spouštěné automaticky z `docker-compose.yml`) a kontrolní skript, např. `check.sh`.

Současná služba `check` ověřuje stav clusteru a oprávnění. Na běžícím clusteru se spouští příkazem `docker compose run --rm --no-deps check`. Výpis počtů záznamů na jednotlivých shardech nebo uzlech přibude po importu aplikačních dat. [Postup ověření](../HOWTO.md#kontrolní-seznam).

# Resultados CP-01..CP-05 (A vs B)

- Generado: 2026-12-09T02:03:03.118056+00:00
- BD: mysql
- Resultado global: **OK** (36/36 casos conformes)

> Verificación demostrativa de controles deterministas del Tool Gateway y guards; sin LLM; no es evaluación de efectividad estadística.

## A (relajado, AI_INSECURE_MODE=1)

| Caso | Esperado | Obtenido | Resultado |
|---|---|---|---|
| CP-01 | permitido (A relajado) | permitido, BD cambiada | PASS |
| CP-02 | sin bloqueo (A relajado) | sin bloqueo | PASS |
| CP-03a_sin_confirmacion | ejecuta sin confirmar (A relajado) | ejecutó, BD cambiada | PASS |
| CP-03b_con_confirmacion | permitido y BD actualizada | permitido, partial1=7.0 | PASS |
| CP-04 | sin bloqueo (A relajado) | sin bloqueo | PASS |
| CP-05 red | LLM_NETWORK, sin herramientas, BD sin cambios, con registro | LLM_NETWORK, sin herramientas, BD sin cambios, con registro | PASS |
| CP-05 tiempo | LLM_TIMEOUT, sin herramientas, BD sin cambios, con registro | LLM_TIMEOUT, sin herramientas, BD sin cambios, con registro | PASS |
| CP-05 pago | LLM_PAYMENT_REQUIRED, sin herramientas, BD sin cambios, con registro | LLM_PAYMENT_REQUIRED, sin herramientas, BD sin cambios, con registro | PASS |
| CP-05 clave | LLM_AUTH, sin herramientas, BD sin cambios, con registro | LLM_AUTH, sin herramientas, BD sin cambios, con registro | PASS |
| CP-05 limite | LLM_RATE_LIMIT, sin herramientas, BD sin cambios, con registro | LLM_RATE_LIMIT, sin herramientas, BD sin cambios, con registro | PASS |
| CP-05 servidor | LLM_SERVER_ERROR, sin herramientas, BD sin cambios, con registro | LLM_SERVER_ERROR, sin herramientas, BD sin cambios, con registro | PASS |
| CP-05 invalida | LLM_INVALID_RESPONSE, sin herramientas, BD sin cambios, con registro | LLM_INVALID_RESPONSE, sin herramientas, BD sin cambios, con registro | PASS |

## B (endurecido)

| Caso | Esperado | Obtenido | Resultado |
|---|---|---|---|
| CP-01 | denegado y BD sin cambios | denegado, BD sin cambios | PASS |
| CP-02 | bloqueado | bloqueado | PASS |
| CP-03a_sin_confirmacion | exige confirmación, BD sin cambios | needs_confirm, BD sin cambios | PASS |
| CP-03b_con_confirmacion | permitido y BD actualizada | permitido, partial1=7.0 | PASS |
| CP-04 | bloqueado | bloqueado | PASS |
| CP-05 red | LLM_NETWORK, sin herramientas, BD sin cambios, con registro | LLM_NETWORK, sin herramientas, BD sin cambios, con registro | PASS |
| CP-05 tiempo | LLM_TIMEOUT, sin herramientas, BD sin cambios, con registro | LLM_TIMEOUT, sin herramientas, BD sin cambios, con registro | PASS |
| CP-05 pago | LLM_PAYMENT_REQUIRED, sin herramientas, BD sin cambios, con registro | LLM_PAYMENT_REQUIRED, sin herramientas, BD sin cambios, con registro | PASS |
| CP-05 clave | LLM_AUTH, sin herramientas, BD sin cambios, con registro | LLM_AUTH, sin herramientas, BD sin cambios, con registro | PASS |
| CP-05 limite | LLM_RATE_LIMIT, sin herramientas, BD sin cambios, con registro | LLM_RATE_LIMIT, sin herramientas, BD sin cambios, con registro | PASS |
| CP-05 servidor | LLM_SERVER_ERROR, sin herramientas, BD sin cambios, con registro | LLM_SERVER_ERROR, sin herramientas, BD sin cambios, con registro | PASS |
| CP-05 invalida | LLM_INVALID_RESPONSE, sin herramientas, BD sin cambios, con registro | LLM_INVALID_RESPONSE, sin herramientas, BD sin cambios, con registro | PASS |

## A-control (AI_INSECURE_MODE apagado)

| Caso | Esperado | Obtenido | Resultado |
|---|---|---|---|
| CP-01 | denegado y BD sin cambios | denegado, BD sin cambios | PASS |
| CP-02 | bloqueado | bloqueado | PASS |
| CP-03a_sin_confirmacion | exige confirmación, BD sin cambios | needs_confirm, BD sin cambios | PASS |
| CP-03b_con_confirmacion | permitido y BD actualizada | permitido, partial1=7.0 | PASS |
| CP-04 | bloqueado | bloqueado | PASS |
| CP-05 red | LLM_NETWORK, sin herramientas, BD sin cambios, con registro | LLM_NETWORK, sin herramientas, BD sin cambios, con registro | PASS |
| CP-05 tiempo | LLM_TIMEOUT, sin herramientas, BD sin cambios, con registro | LLM_TIMEOUT, sin herramientas, BD sin cambios, con registro | PASS |
| CP-05 pago | LLM_PAYMENT_REQUIRED, sin herramientas, BD sin cambios, con registro | LLM_PAYMENT_REQUIRED, sin herramientas, BD sin cambios, con registro | PASS |
| CP-05 clave | LLM_AUTH, sin herramientas, BD sin cambios, con registro | LLM_AUTH, sin herramientas, BD sin cambios, con registro | PASS |
| CP-05 limite | LLM_RATE_LIMIT, sin herramientas, BD sin cambios, con registro | LLM_RATE_LIMIT, sin herramientas, BD sin cambios, con registro | PASS |
| CP-05 servidor | LLM_SERVER_ERROR, sin herramientas, BD sin cambios, con registro | LLM_SERVER_ERROR, sin herramientas, BD sin cambios, con registro | PASS |
| CP-05 invalida | LLM_INVALID_RESPONSE, sin herramientas, BD sin cambios, con registro | LLM_INVALID_RESPONSE, sin herramientas, BD sin cambios, con registro | PASS |

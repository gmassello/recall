# Traducción al español del post (solo para revisar; se publica en inglés)

**Título:** "Mi agente de IA buscaba y buscaba y nunca respondía. Sentry me mostró por qué"

*Esta es una participación en el [Sentry Agent Tracing Challenge](https://dev.to/challenges/sentry-2026-12-02).*

## Qué construí

**recall** ayuda a la persona de guardia a resolver problemas más rápido.

Entra un ticket, por ejemplo "una PC se reinicia una y otra vez después de la actualización de anoche". Un agente de IA busca problemas parecidos que ya se resolvieron y escribe un diagnóstico: qué falló, cómo arreglarlo, qué tan seguro está y en qué problema pasado se basó.

El agente tiene tres herramientas:

- **buscar en memoria:** encuentra problemas pasados que se parecen a este;
- **consultar incidentes:** busca problemas pasados con filtros, como "solo PCs";
- **enviar diagnóstico:** da la respuesta final. Es la única forma de terminar.

Hay una regla que importa mucho: si nunca se resolvió nada parecido, el agente tiene que decir "no sé" en vez de inventar.

**Hecho antes, con crédito.** recall lo armé primero para el hackathon CockroachDB × AWS: el agente, su memoria y el deploy. Todo lo de este post es nuevo para este desafío:

- trazar el agente con Sentry;
- los dos arreglos a los que me llevaron las trazas;
- una prueba de 72 corridas, antes y después de los arreglos.

## Demo

El video de YouTube (https://youtu.be/EqbpnNzfjaY) va embebido.

Probalo en vivo: https://d2n13wfb8jv9v.cloudfront.net. Sin login: abrís un ticket y apretás **Diagnose**. Cada corrida aparece en Sentry.

## Código

https://github.com/gmassello/recall

Todo el código de trazado está en un solo archivo: `backend/app/agent/loop.py`. El script de la prueba es `backend/scripts/eval_tickets.py` y los resultados están en `docs/sentry-eval.md`.

## En qué nos ayudó Sentry, en corto

1. Sentry registró cada corrida del agente: cada llamada al modelo de IA, cada herramienta que usó, los tokens y el costo.
2. Cada ticket quedó como una conversación, así todos los intentos sobre el mismo ticket se ven juntos.
3. En las pruebas, 5 de 36 corridas terminaban sin respuesta, y las trazas mostraron por qué.
4. El agente repetía búsquedas que no encontraban nada, la conversación crecía hasta 6.6K tokens y se le acababan los turnos.
5. Una llamada a herramienta pedía 50 filas de una vez y llenaba la conversación para nada.
6. Aun ofreciéndole solo la herramienta de "dar tu respuesta", el modelo llamaba a otra.
7. Entonces hice que el último turno siempre dé una respuesta, limité las consultas a 10 filas y corto antes cuando no hay nada que encontrar.
8. Correr cada versión en su propio entorno de Sentry me dejó comparar antes y después: 36 de 36 con respuesta, 25% menos de tokens, 17% más rápido, unos US$0.60 por todas las pruebas.
9. Las trazas también muestran lo que sigue caro: en dos tickets las búsquedas encuentran problemas parecidos pero que no sirven, así que el corte temprano nunca se activa.
10. Y Sentry detectó un problema de privacidad: la demo pública guardaba la IP de cada visitante. Lo apagué.

## Cómo tracé el agente con Sentry

Agregué el trazado a mano con el SDK de Sentry para Python. Cada corrida registra tres tipos de pasos:

- **la corrida entera** (`gen_ai.invoke_agent`). El id del ticket es el id de la conversación, así cada ticket es una conversación en Sentry;
- **cada llamada al modelo de IA** (`gen_ai.chat`): qué se le mandó, qué respondió, qué modelo respondió y cuántos tokens usó;
- **cada llamada a herramienta** (`gen_ai.execute_tool`): qué pidió el agente y qué recibió.

Así se registra una llamada al modelo:

(Acá va el mismo bloque de código Python del post en inglés.)

El agente puede correr con Gemini, Claude o Bedrock, así que todo el trazado está en un solo lugar. El código del modelo solo informa cuántos tokens usó.

Dos cosas me hicieron tropezar:

- **Cada llamada al modelo aparecía dos veces.** El trazado automático de Sentry para Gemini y Claude registraba la misma llamada otra vez, así que lo apagué.
- **La IP de los visitantes.** La demo es pública, y Sentry guardaba la dirección IP de cada visitante como "usuario". Un ajuste lo apagó (`data_collection={"user_info": False}`), y un test se asegura de que siga apagado.

## Qué mostraron las trazas

### 1. Cómo rinde el agente

Una corrida buena, como la del video, tarda unos 9 segundos:

- 3 llamadas al modelo de IA: buscar en memoria → consultar incidentes → enviar diagnóstico;
- 4.3K tokens en total, menos de un centavo.

La página Agents de Sentry muestra el costo, las corridas y las llamadas a herramientas. Dentro de una conversación se ve cómo crece en cada paso: 625 → 1.4K → 2.2K tokens.

### 2. Qué salió mal

Para medir el agente, corrí cada uno de mis 12 tickets de prueba 3 veces. **5 de las 36 corridas nunca dieron una respuesta.** En Sentry, las cinco se veían igual:

- seis llamadas al modelo de IA y ninguna respuesta final;
- la conversación agrandándose en cada paso: 643 → 1.4K → 2.2K → 2.7K → 4K → 6.6K tokens;
- búsquedas que no encontraban nada, se reformulaban y se repetían, una vez pidiendo 50 filas;
- la corrida chocando con el límite de 6 pasos.

El agente nunca decidía que ya tenía suficiente. Para un ticket sin nada parecido en el pasado, es el peor comportamiento: la respuesta correcta es "no hay nada parecido en memoria", y tiene que llegar rápido.

Mi primer arreglo fue ofrecer solo la herramienta "enviar diagnóstico" en el último paso. Las trazas mostraron que no alcanzaba: el modelo llamó igual a "consultar incidentes", aunque no estaba ofrecida.

### 3. Cómo lo arreglé

1. **El último paso tiene que responder.** En el último paso, al modelo se le indica que tiene que llamar a "enviar diagnóstico". Si pide cualquier otra herramienta, esa herramienta no corre, y Sentry la muestra como `tool_not_offered`.
2. **Cortar antes cuando la memoria está vacía.** Después de 2 búsquedas que no encuentran nada, el paso siguiente es el último.
3. **Como mucho 10 filas por consulta**, para que una sola llamada no inunde la conversación.

Después corrí las mismas 36 pruebas otra vez:

| | antes | después | cambio |
|---|---|---|---|
| corridas con respuesta correcta | 31 de 36 | **36 de 36** | ya no quedan corridas sin respuesta |
| tokens enviados al modelo | 271K | 203K | **25% menos** |
| llamadas a herramientas | 112 | 87 | 22% menos |
| segundos por corrida | 20.4 | 17.0 | 17% más rápido |

Los tickets que ya andaban siguen encontrando los mismos problemas pasados. Las 72 corridas costaron unos US$0.60.

## Trazas y capturas

1. **La página Agents:** costo, corridas y llamadas a herramientas, y la conversación del ticket de la demo.
2. **Una corrida paso a paso:** la llamada al modelo seleccionada muestra el modelo (`gemini-3.8-flash`), 533 tokens de entrada, 94 de salida y el costo.
3. **Una llamada a herramienta:** "buscar en memoria", lo que pidió el agente y los problemas pasados que recibió.
4. **Antes del arreglo:** seis llamadas al modelo, la conversación creciendo hasta 6.6K tokens, una consulta pidiendo 50 filas y ninguna respuesta final.
5. **Después del arreglo:** el mismo ticket; las consultas quedan limitadas a 10 filas y la corrida termina con "enviar diagnóstico".

## Bonus

- **Conversaciones:** cada ticket es una conversación en Sentry, así todas sus corridas se ven juntas.
- **Llamadas a herramientas rotas:** cuando el modelo pide una herramienta que no se le dio, Sentry la muestra como `tool_not_offered` en vez de que la herramienta corra igual.
- **Tokens desperdiciados:** las trazas mostraron conversaciones creciendo hasta 6.6K tokens en corridas que nunca respondían. El arreglo bajó 25% los tokens enviados al modelo.

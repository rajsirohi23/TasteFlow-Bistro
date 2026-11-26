# AI Lab: how to use it and how to show it to your teacher

The AI Lab (owner login -> AI Lab) is a **report card for the assistant**. It tests it with real sentences in
English, हिन्दी and Hinglish and shows the results in plain words. Nothing there changes your menu or orders.

## The three scores at the top
1. **Honest score (79-82%)**: first run on sentences the rules had never seen. This is the number to quote.
2. **The whole assistant**: what guests really get (rules first, the free AI when the rules are unsure). Press **Measure now**.
3. **Free AI alone**: how good your Ollama model is by itself. Press **Test connection**, then **Measure**.

## The sections
- **What is it good at?** Pick a set of test sentences; see accuracy by job (finding food, building an order, questions about dishes, owner assistant...) and by language.
- **Where it goes wrong**: each failure in plain words ("should: Add to cart, did: Answer a question about a dish").
- **Try a sentence**: type anything and see how the **rules** and the **free AI** understand it side by side, with timings. Nothing is executed.
- **Save as test sentence**: if an answer is wrong, say what it should mean. It joins "Your test sentences" and is re-checked every time.
- **Progress over time**: every measurement is saved and drawn as a chart, so you can show improvement.
- **Messages it could not understand**: real chat messages the assistant failed on. Press "Try it" to test one.
- **Download report**: a printable HTML report (open it and use Print -> Save as PDF) for your project file.

## A 5-minute demo for your teacher
1. Show the three scores. Say: "On sentences it had never seen, the built-in rules understand about 8 in 10. The 100% sets are ones I tuned on, so I don't quote them."
2. In **Try a sentence** type `bhai ek pizza aur do cold coffee add kar do` (two orders in one sentence) and `biryani chahiye` (it knows two biryanis exist and will ask which). Show the rules and AI columns.
3. Type a sentence it gets wrong, save it as a test sentence, and show it appears in "Your test sentences" with a red mark.
4. Press **Measure now** on the whole assistant and show the progress chart gaining a point.
5. Click **Download report** and show the file.

## Honest answers to likely questions
- *Why trust the numbers?* Fresh sentence sets were run once before any tuning; those first-run scores are recorded in the report. All sentences were written by the developer, so real users will phrase things in unexpected ways.
- *Why not just use the AI for everything?* A small free local model is weaker and slower than paid ones, so rules go first. The backend also checks everything the AI returns and computes every price and order itself.

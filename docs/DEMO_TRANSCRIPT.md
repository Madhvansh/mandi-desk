# Demo narration

The narration of the demo recording, as spoken, with the time each part starts. The voice is an AI voice, Sarvam Bulbul v4-flash: the same text-to-speech model the app uses for its Listen button. The same text is shown as captions in the video.

**0:00** Mandi desk: a chat app for the market manager of a farmer producer organisation near Lasalgaon, Nashik. Before the morning auction they must decide: sell the onion at the home mandi, or send trucks to another yard, and is it worth the freight? Today that is a price sheet and a calculator. The data: Agmarknet daily prices, 26,354 rows.

**0:25** The question: 160 quintals of red onion at Lasalgaon, 70-quintal trucks, at most one truck per mandi, within 150 km. Where should each truck go? The model is DeepSeek V4.1 Flash on Sarvam Token Factory. It picks one of five tools that the chat service discovered from the MCP server.

**0:47** The answer: 70 quintals to Nashik, 70 to Sinner, and 20 sold at home. That is ₹16,084 more than selling everything at Lasalgaon. Every green figure was matched to a fact the tool returned, before the reply was shown.

**1:04** The receipt: the tool call, plan_trucks, with its arguments, the rule it applied and its assumptions. The tool solves the plan exactly. The model only writes the sentence. The receipt also names the lines of the CSV behind each price.

**1:20** So the answer can be checked against the dataset by hand. Printing those lines: Lasalgaon 2,100, Nashik 2,300, Sinner 2,250. The road distances: 56.8 km and 48.4 km. 70 quintals earn ₹200 more at Nashik and ₹150 more at Sinner, less the trucks at ₹80 a km. That gives 16,084: the same figure as the reply. The service log shows the question, the tool call, the result and the reply.

**1:53** The app is also honest about its own rule. Tried on the last 60 days of prices, this plan would have made ₹2,16,918 less than selling at home, and the reply says so. From Yeola, the same rule made ₹3,16,712 more. The question can also be asked by voice, in Marathi, Hindi or English, with Sarvam's speech models.

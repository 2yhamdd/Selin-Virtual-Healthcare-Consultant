
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI

load_dotenv()

model = ChatOpenAI(
    model="gpt-4.1-mini",
    temperature=0.2
)

response = model.invoke(
    "You are the TipWay healthcare assistant. "
    "Introduce yourself in one short, friendly sentence."
)

print("\nOpenAI connection successful!")
print("AI response:")
print(response.content)

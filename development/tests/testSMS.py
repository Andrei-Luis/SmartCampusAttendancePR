import requests
from getpass import getpass

apiKey = input("Enter your TextBee API key: ")

deviceId = "6b0f590e1d68a29fb7afaa1e"

url = "https://api.textbee.dev/api/v1/gateway/send-sms"

headers = {
    "x-api-key": apiKey,
    "Content-Type": "application/json"
}

phoneNumber = input("Recipient phone number (+63...): ")

data = {
    "recipients": [phoneNumber],
    "message": "Hello! This is a test SMS from SmartCampusAttendance.",
    "deviceId": deviceId
}

try:
    response = requests.post(
        url,
        headers=headers,
        json=data,
        timeout=30
    )

    print("Status code:", response.status_code)
    print("Response:", response.text)

except requests.RequestException as error:
    print("Request failed:", error)
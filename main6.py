import speech_recognition as sr
import pyttsx3
import pywhatkit
import wikipedia
import datetime
import requests
import threading
import queue
import time

phone_numbers = {
    "ravi": "1234567890",
    "tessa": "3647383373",
    "aarav": "9876543210",
    "ananya": "9123456789",
    "vivaan": "9345678901",
    "diya": "9456123789",
    "advik": "9081726354",
    "isha": "9765432109",
    "krishna": "9584736251",
    "meera": "9836472510",
    "arjun": "9658471230",
    "aisha": "9784521360",
    "rehan": "9347856210",
    "tara": "9823647150",
    "kabir": "9753186420",
    "saanvi": "9632541870",
    "ronit": "9564782310",
    "riya": "9873416520",
    "laksh": "9527164830",
    "simran": "9812654370",
    "aradhya": "9485637210",
    "ishaan": "9354782160",
    "kavya": "9645128370",
}

bank_account_numbers = {
    "tt": "6308363836",
    "ravi": "123456789012",
    "ananya": "987654321098",
    "arjun": "456789123456",
    "meera": "234567890123",
    "rahul": "765432109876",
    "kavya": "890123456789",
    "rohit": "678901234567",
    "isha": "345678901234",
    "tanish": "912345678901"
}

r = sr.Recognizer()
engine = pyttsx3.init()
voices = engine.getProperty('voices')
if len(voices) > 1:
    engine.setProperty('voice', voices[1].id)

command_queue = queue.Queue()
speaking = False

def speak(text):
    global speaking
    if speaking:
        return  # Prevent overlapping speech
    speaking = True
    def speak_thread():
        global speaking
        engine.say(text)
        engine.runAndWait()
        speaking = False
    threading.Thread(target=speak_thread, daemon=True).start()

def process_command(command):
    global speaking
    command = command.lower()

    if 'stop' in command:
        if speaking:
            engine.stop()
            speaking = False
        return  # Stop any ongoing response without speaking

    if 'play' in command:
        query = command.replace('play', '').strip()
        if query:
            speak(f'Playing {query}')
            pywhatkit.playonyt(query)
        else:
            speak("What would you like to play?")

    elif 'date' in command:
        today = datetime.date.today()
        speak(f"Today's date is {today}")

    elif 'time' in command:
        now = datetime.datetime.now().strftime('%I:%M %p')
        speak(f"The current time is {now}")

    elif 'who is' in command:
        person = command.replace('who is', '').strip()
        if person:
            try:
                info = wikipedia.summary(person, sentences=2)
                speak(info)
            except wikipedia.exceptions.DisambiguationError:
                speak(
                    f"There are multiple results for {person}. Please be more specific. Try one of these: {', '.join(wikipedia.search(person)[:3])}")  # Suggest top 3 results
            except wikipedia.exceptions.PageError:
                search_results = wikipedia.search(person)
                if search_results:
                    speak(
                        f"I couldn't find a direct page for {person}. Did you mean one of these? {', '.join(search_results[:3])}")
                else:
                    speak(
                        f"I couldn't find information on {person}. Please try a different name or check the spelling.")
            except Exception as e:
                speak(f"There was an error looking up {person}. Please try again later.")
        else:
            speak("Who would you like to know about?")

    elif 'tell me about' in command:
        query = command.replace('tell me about', '').strip()
        if query:
            try:
                info = wikipedia.summary(query, sentences=2)
                speak(info)
            except wikipedia.exceptions.DisambiguationError:
                speak(
                    f"There are multiple results for {query}. Please be more specific. Try one of these: {', '.join(wikipedia.search(query)[:3])}")  # Suggest top 3 results
            except wikipedia.exceptions.PageError:
                search_results = wikipedia.search(query)
                if search_results:
                    speak(
                        f"I couldn't find a direct page for {query}. Did you mean one of these? {', '.join(search_results[:3])}")
                else:
                    speak(
                        f"I couldn't find information on {query}. Please try a different name or check the spelling.")
            except Exception as e:
                speak(f"There was an error looking up {query}. Please try again later.")
        else:
            speak("What would you like to know about?")

    elif 'phone number' in command:
        for name in phone_numbers.keys():
            if name in command:
                speak(f"{name}'s phone number is {phone_numbers[name]}")
                return
        speak("I couldn't find a phone number for that name.")

    elif 'account number' in command:
        for name in bank_account_numbers.keys():
            if name in command:
                speak(f"{name}'s bank account number is {bank_account_numbers[name]}")
                return
        speak("I couldn't find a bank account number for that name.")

    elif 'what are you' in command:
        speak(
            "I am your diva your voice assistant, built using Python. I can help with tasks like playing music, telling the time, and more!")

    elif 'what is my current location' in command:
        try:
            response = requests.get('https://ipapi.co/json/')
            data = response.json()
            if response.status_code == 200:
                location = f"You are approximately in {data['city']}, {data['region']}, {data['country']}"
                speak(location)
            else:
                speak("Sorry, I couldn't retrieve your location details.")
        except Exception as e:
            speak("I couldn't retrieve your location. Please check your internet connection or try again later.")

    else:
        speak("Command not recognized. Please try again.")

def listen_thread():
    while True:
        try:
            with sr.Microphone() as source:
                r.adjust_for_ambient_noise(source)
                print('Listening... Say your command.')
                audio = r.listen(source)
                command = r.recognize_google(audio).lower()
                command_queue.put(command)
        except sr.UnknownValueError:
            pass  # Ignore unrecognized speech
        except sr.RequestError:
            pass  # Ignore request errors
        except Exception as e:
            print(f"Error in listening: {e}")

if __name__ == "__main__":
    # Start the listening thread
    threading.Thread(target=listen_thread, daemon=True).start()

    speak("Welcome, master. Any Command?")

    while True:
        if not command_queue.empty():
            command = command_queue.get()
            print(f"You said: {command}")
            process_command(command)
        time.sleep(0.1)  # Small delay to prevent busy waiting

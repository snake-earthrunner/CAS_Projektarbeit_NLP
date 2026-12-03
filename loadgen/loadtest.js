// Lasttest für den Classifier-Dienst. Startet mit k6 (siehe README).
import http from 'k6/http';
import { check } from 'k6';

// Lastprofil: so viele "virtuelle Nutzer" schicken gleichzeitig Kommentare.
// Jeder Nutzer schickt den nächsten Kommentar, sobald die Antwort da ist.
export const options = {
  stages: [
    { duration: '30s', target: 8 },    // langsam hochfahren
    { duration: '2m',  target: 16 },   // Dauerlast
    { duration: '1m',  target: 40 },   // Spitze: maximale Last
    { duration: '30s', target: 0 },    // herunterfahren
  ],
};

const URL = __ENV.CLASSIFIER_URL || 'http://classifier-service:8080/classify';

// Testkommentare auf Englisch, zwei je Label (das Modell ist englisch trainiert)
const KOMMENTARE = [
  'The article ignores the data from the latest report, which shows the opposite.',
  'The numbers in the third paragraph do not match the official statistics.',
  'Great piece, I fully agree with every point you made.',
  'Exactly what I was thinking, thank you for writing this.',
  'You are an idiot if you believe this nonsense.',
  'What a pathetic, brainless author.',
  'People from that group are all criminals and should be kicked out.',
  'Those people do not belong in our country.',
  'Oh sure, because politicians have always kept their promises.',
  'Wow, what a groundbreaking insight. Nobody could have seen that coming.',
  'Buy cheap watches now at www.best-deals.example, click here!',
  'Win a free holiday, just send us your details today.',
];

export default function () {
  // Jeder Nutzer nimmt reihum einen anderen Kommentar
  const text = KOMMENTARE[(__VU + __ITER) % KOMMENTARE.length];
  const antwort = http.post(URL, JSON.stringify({ comment: text }), {
    headers: { 'Content-Type': 'application/json' },
  });
  // Prüft jede Antwort: Status 200 und ein Label ist enthalten
  check(antwort, {
    'Status 200': (r) => r.status === 200,
    'Label vorhanden': (r) => r.status === 200 && r.json('label') !== undefined,
  });
}

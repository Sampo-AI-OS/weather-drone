# Quick Start Guide

## 🚀 Nopea Aloitus (5 minuuttia)

### 1. Ensimmäinen Kerta - Täydellinen Setup

**Windows PowerShell:**
```powershell
cd "c:\Users\Harri Lanzett\Desktop\Deepsite_artifactst\Weather_drone"
.\setup.ps1
```

**Windows Command Prompt:**
```cmd
cd c:\Users\Harri Lanzett\Desktop\Deepsite_artifactst\Weather_drone
setup.bat
```

### 2. Virtual Environment Aktivointi (Joka Kerta)

**PowerShell:**
```powershell
.\venv\Scripts\Activate.ps1
```

**Command Prompt:**
```cmd
venv\Scripts\activate.bat
```

### 3. Järjestelmän Käyttö

**Interaktiivinen Moodi (Suositeltava):**
```bash
python main.py
```

**CLI Moodi (Automatisointi):**
```bash
python main.py --cli
```

**API Simulaattori:**
```bash
python api_simulator.py
```

---

## 📁 Tiedostorakenne

```
Weather_drone/
├── venv/                          # Virtual environment (älä muokkaa!)
├── models.py                      # SQLAlchemy ORM-määritelmät ✓
├── database.py                    # Tietokannan hallinta ✓
├── config.py                      # Konfiguraatioasetukset ✓
├── sample_data.py                 # Näytetietojen luonti ✓
├── api_simulator.py               # API simulaattori ✓
├── main.py                        # Pääohjelma ✓
├── requirements.txt               # Python-riippuvuudet
├── README.md                      # Projektin dokumentaatio
├── IMPLEMENTATION.md              # Toteutusopas
├── QUICKSTART.md                  # Tämä tiedosto
├── setup.ps1                      # PowerShell setup-skripti
├── setup.bat                      # Batch setup-skripti
├── .gitignore                     # Git-poissulkemisasetukset
└── drone_system.db               # SQLite tietokanta (luodaan automaattisesti)
```

---

## 🎯 Ensimmäiset Vaiheet

### Vaihe 1: Tietokannan Alustus
```bash
python database.py
# Tulosteen pitäisi näyttää: "Database initialized successfully"
```

### Vaihe 2: Näytetietojen Luonti
```bash
python sample_data.py
# Näet:
# ✓ 2 drones created
# ✓ 2 sensors created
# ✓ 2 energy transmissions created
# jne...
```

### Vaihe 3: API Simulaattorin Testi
```bash
python api_simulator.py
```

Pitäisi näyttää:
```
============================================================
High-Altitude Renewable Energy Drone System - API Simulator
============================================================

1. SYSTEM HEALTH SUMMARY
   total_drones: 2
   active_flights: 1
   total_power_output_kW: 95.0
   system_status: WARNING
   ...
```

---

## 💡 Hyödylliset Komennot

### Näytä Kaikkien Droneiden Tiedot
```python
from api_simulator import DroneOperationSimulator
sim = DroneOperationSimulator()
print(sim.get_drone_fleet())
```

### Näytä Aktiivisia Lentoja
```python
from api_simulator import DroneOperationSimulator
sim = DroneOperationSimulator()
flights = sim.get_active_flights()
for f in flights:
    print(f)
```

### Näytä Huoltovaroituksia
```python
from api_simulator import DroneOperationSimulator
sim = DroneOperationSimulator()
alerts = sim.get_maintenance_alerts(severity_threshold=2)
for a in alerts:
    print(a)
```

### Tietokannan Nollaus
```bash
# Poista vanhat tiedot
rm drone_system.db

# Luo uusi tietokanta
python database.py

# Generoi uudet näytetiedot
python sample_data.py
```

---

## 🔧 Ongelmien Ratkaiseminen

### Ongelma: "ModuleNotFoundError: No module named 'sqlalchemy'"
**Ratkaisu:**
```bash
# Varmista, että venv on aktivoitu
.\venv\Scripts\Activate.ps1

# Asenna riippuvuudet
pip install -r requirements.txt
```

### Ongelma: "Permission denied" (tietokanta)
**Ratkaisu:**
```bash
# Poista lukittu tietokanta
rm drone_system.db

# Alusta uudelleen
python database.py
```

### Ongelma: venv ei aktivoidu
**Ratkaisu Windows PowerShell:**
```powershell
# Poista PowerShell execution policy-rajoitus
Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser

# Yritä uudelleen
.\venv\Scripts\Activate.ps1
```

---

## 📊 Tietokannan Sisältö

Luotu data sisältää:

| Objekti | Määrä | Kuvaus |
|---------|-------|--------|
| Drones | 2 | DRONE-001-ALPHA, DRONE-002-BETA |
| Sensors | 2 | Thermal, Barometric, LiDAR |
| Energy TX | 2 | Mikroaaltosäteilyä 45-50 kW |
| Flights | 2 | 1 aktiivinen, 1 valmis |
| Alerts | 2 | Vakavuus 2-3 |
| Weather Data | 2 | Viimeisimmät mittaukset |

---

## 🎓 Seuraavat Askeleet

1. **Tutustu API Simulaattoriin**
   ```bash
   python api_simulator.py
   ```

2. **Tutkiskele Koodia**
   - Avaa `models.py` nähdäksesi tietokannan rakenteet
   - Avaa `api_simulator.py` nähdäksesi saatavilla olevat kyselyt

3. **Muokkaa Näytetietoja**
   - Muokkaa `sample_data.py` uusien droonien lisäämiseksi
   - Suorita `python sample_data.py` uudelleen

4. **Kehitä Omia Toimintoja**
   - Luo uusi skripti `custom_analysis.py`
   - Käytä malleja ja API-simulaattoria

---

## 📚 Lisää Resursseja

- **README.md** - Yksityiskohtainen dokumentaatio
- **IMPLEMENTATION.md** - Toteutusopas vaiheille 2-4
- **models.py** - Lähdekoodikommentit tietokannan kaavoista
- **config.py** - Kaikki säädettävät parametrit

---

## ✓ Setup Valmis!

Järjestelmä on nyt valmis käyttöön. Seuraavasta kerrasta riittää:

```bash
cd "c:\Users\Harri Lanzett\Desktop\Deepsite_artifactst\Weather_drone"
.\venv\Scripts\Activate.ps1
python main.py
```

Koodillä menestystä! 🚀

---

**Viimeksi päivitetty**: 9. joulukuuta 2025  
**Versio**: 1.0.0  
**Status**: ✓ Tuotantovalmis

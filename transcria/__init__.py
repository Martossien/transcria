import os

# pyannote.audio embarque une télémétrie ACTIVÉE par défaut : à chaque diarisation, la durée du
# fichier et le nombre de locuteurs demandé partent vers un serveur de son éditeur. Une application
# auto-hébergée n'émet rien vers un tiers à l'insu de l'exploitant : coupée ici, AVANT tout import
# de pyannote (la variable est lue à l'import, et les sous-process en héritent). `setdefault` :
# un exploitant qui la veut la réactive par l'environnement.
os.environ.setdefault("PYANNOTE_METRICS_ENABLED", "false")

__version__ = "0.4.8"

"""Can anyone tell what broke from the error message alone? A lineup test for your error messages."""

from .analysis import Analysis, analyse
from .findings import Finding
from .lineup import Lineup, LineupMaker, Question
from .models import Site
from .store import Store
from .trial import Trial, run
from .witness import OllamaWitness, OpenAIWitness, Witness, WitnessError

__version__ = "0.1.0"

__all__ = [
    "Analysis", "Finding", "Lineup", "LineupMaker", "OllamaWitness", "OpenAIWitness", "Question", "Site",
    "Store", "Trial", "Witness", "WitnessError", "__version__", "analyse", "run",
]

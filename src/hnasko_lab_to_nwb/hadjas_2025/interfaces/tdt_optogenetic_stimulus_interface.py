"""Optogenetic stimulation trains of the TDT blocks of a session, as ndx-optogenetics epochs."""

import logging
from pathlib import Path
from typing import List
import numpy as np

from pydantic import DirectoryPath, validate_call
from pynwb.file import NWBFile

from hnasko_lab_to_nwb.hadjas_2025.utils.tdt_blocks import read_tdt_epocs, read_tdt_start_timestamp
from hnasko_lab_to_nwb.hadjas_2025.utils.train_durations import (
    TRAIN_DURATION_LABEL_TO_S,
    count_pulses,
    label_train_duration,
)
from neuroconv.basetemporalalignmentinterface import BaseDataInterface
from neuroconv.tools.nwb_helpers import _add_device_to_nwbfile
from neuroconv.utils import DeepDict

logger = logging.getLogger(__name__)


def get_optogenetic_experiment_metadata(nwbfile: NWBFile, metadata: dict):
    """Get or create the OptogeneticExperimentMetadata in the NWBFile.

    Builds the viral vectors, injections and effectors of metadata["Optogenetics"], and the OptogeneticSitesTable
    with one row per stimulation site. The optical fiber and excitation source of each row are added to
    nwbfile.devices from the shared "Devices" registry. The result is added to nwbfile.lab_meta_data.

    Parameters
    ----------
    nwbfile : NWBFile
        The in-memory object to add the data to.
    metadata : dict
        Metadata dictionary with the "Optogenetics" section and the "Devices" and "DeviceModels" registry.

    Returns
    -------
    OptogeneticExperimentMetadata
        The OptogeneticExperimentMetadata object.

    Raises
    ------
    ValueError
        If metadata["Optogenetics"] has no effector.
    """
    from ndx_optogenetics import (
        OptogeneticSitesTable,
        OptogeneticViruses,
        OptogeneticVirusInjections,
        OptogeneticEffectors,
        OptogeneticExperimentMetadata,
    )
    from ndx_ophys_devices import (
        Effector,
        ViralVector,
        ViralVectorInjection,
    )

    # Reuse the optogenetic experiment metadata if it was already added (its name is fixed by ndx-optogenetics)
    for lab_meta_data in nwbfile.lab_meta_data.values():
        if isinstance(lab_meta_data, OptogeneticExperimentMetadata):
            return lab_meta_data

    optogenetics_metadata = metadata["Optogenetics"]

    # Add Viral Vectors, Injections, and Effectors
    key_to_viral_vector = {
        key: ViralVector(**viral_vector_metadata)
        for key, viral_vector_metadata in optogenetics_metadata.get("OptogeneticViruses", {}).items()
    }
    viruses = OptogeneticViruses(viral_vectors=list(key_to_viral_vector.values())) if key_to_viral_vector else None

    key_to_injection = {}
    for key, injection_metadata in optogenetics_metadata.get("OptogeneticVirusInjections", {}).items():
        injection_metadata = dict(injection_metadata)
        injection_metadata["viral_vector"] = key_to_viral_vector[injection_metadata.pop("viral_vector_metadata_key")]
        key_to_injection[key] = ViralVectorInjection(**injection_metadata)
    virus_injections = (
        OptogeneticVirusInjections(viral_vector_injections=list(key_to_injection.values()))
        if key_to_injection
        else None
    )

    key_to_effector = {}
    for key, effector_metadata in optogenetics_metadata.get("OptogeneticEffectors", {}).items():
        effector_metadata = dict(effector_metadata)
        injection_key = effector_metadata.pop("viral_vector_injection_metadata_key", None)
        if injection_key is not None:
            effector_metadata["viral_vector_injection"] = key_to_injection[injection_key]
        key_to_effector[key] = Effector(**effector_metadata)
    if len(key_to_effector) == 0:
        raise ValueError("At least one effector must be specified in the metadata.")
    effectors = OptogeneticEffectors(effectors=list(key_to_effector.values()))

    # Optogenetic sites, with devices from the shared Devices registry
    sites_table_metadata = optogenetics_metadata["OptogeneticSitesTable"]
    optogenetic_sites_table = OptogeneticSitesTable(
        name=sites_table_metadata["name"], description=sites_table_metadata["description"]
    )
    for row_metadata in sites_table_metadata["rows"].values():
        row_data = {}
        for field in ("optical_fiber", "excitation_source"):
            if f"{field}_metadata_key" in row_metadata:
                row_data[field] = _add_device_to_nwbfile(
                    nwbfile=nwbfile, metadata=metadata, metadata_key=row_metadata[f"{field}_metadata_key"]
                )
        if "effector_metadata_key" in row_metadata:
            row_data["effector"] = key_to_effector[row_metadata["effector_metadata_key"]]
        optogenetic_sites_table.add_row(**row_data)

    # Optogenetic Experiment Metadata
    optogenetic_experiment_metadata = OptogeneticExperimentMetadata(
        stimulation_software=optogenetics_metadata["stimulation_software"],
        optogenetic_sites_table=optogenetic_sites_table,
        optogenetic_viruses=viruses,
        optogenetic_virus_injections=virus_injections,
        optogenetic_effectors=effectors,
    )
    nwbfile.add_lab_meta_data(optogenetic_experiment_metadata)

    return optogenetic_experiment_metadata


def get_train_hed_annotation(train_duration: str, stimulus_frequency: float) -> str:
    """Get the HED annotation of a stimulation train, e.g. "(Duration/1 s, (Def/Optogenetic-train, Frequency/40 Hz))".

    The train is the Optogenetic-train definition of the HED section of the metadata, with its pulse frequency.
    Duration is a temporal tag, so it is grouped with the train it times.

    Parameters
    ----------
    train_duration : str
        The protocol duration of the train, as given by label_train_duration (e.g. "250ms").
    stimulus_frequency : float
        The pulse frequency of the train, in Hz.

    Returns
    -------
    str
        The HED annotation of the train.
    """
    duration_in_s = TRAIN_DURATION_LABEL_TO_S[train_duration]
    return f"(Duration/{duration_in_s:g} s, (Def/Optogenetic-train, Frequency/{stimulus_frequency:g} Hz))"


def add_hed_lab_metadata(nwbfile: NWBFile, metadata: dict) -> None:
    """Add the HED schema version and definitions of metadata["HED"] to the NWBFile, if they are not there yet.

    The HedLabMetaData (named "hed_schema" by ndx-hed) states which HED schema the HED columns of the file use, and
    holds the definitions that their annotations refer to with Def/<name>.

    Parameters
    ----------
    nwbfile : NWBFile
        The in-memory object to add the data to.
    metadata : dict
        Metadata dictionary with the "HED" section ("hed_schema_version" and "definitions").
    """
    from ndx_hed import HedLabMetaData

    if "hed_schema" in nwbfile.lab_meta_data:
        return
    nwbfile.add_lab_meta_data(
        HedLabMetaData(
            hed_schema_version=metadata["HED"]["hed_schema_version"],
            definitions=metadata["HED"]["definitions"],
        )
    )


class Hadjas2025TDTOptogeneticStimulusInterface(BaseDataInterface):
    """Write the optogenetic stimulation trains of the TDT blocks of a session as one epochs table.

    Input files: the TDT block folders of one session (.Tbk, .Tdx, .tev, .tin and .tsq files). AnyMaze sends a TTL
    to TDT Synapse with each stimulation train, and Synapse stores its onset and offset as an epoc, under a name per
    train duration (e.g. "s1s_", varying-durations protocol) or per pulse frequency (e.g. "H10_", varying-frequencies
    protocol). The epocs of all blocks are read, with times from the start of the first block.

    NWB objects written:

    - the OptogeneticExperimentMetadata in nwbfile.lab_meta_data (viral vectors, injections, effectors and the
      OptogeneticSitesTable), and the optical fiber and excitation source of each site in nwbfile.devices.
    - the HedLabMetaData in nwbfile.lab_meta_data (HED schema version and definitions, metadata["HED"]).
    - an OptogeneticEpochsTable in nwbfile.intervals, named by metadata["Optogenetics"]["OptogeneticEpochsTable"],
      with one row per train in time order. Besides the ndx-optogenetics columns it has stimulus_frequency,
      train_duration (the protocol duration of the train), tdt_block (the block folder name) and HED (the HED
      annotation of the train, see get_train_hed_annotation). Trains without an offset, of zero length or of a
      duration that is not the protocol's are left out and logged.
    """

    keywords = ("processed optogenetic stimulus",)
    display_name = "Hadjas2025TDTOptogeneticStimulus"
    info = "Data Interface for converting optogenetic stimulus data from .tdt files from Hnasko Lab."
    associated_suffixes = ("Tbk", "Tdx", "tev", "tin", "tsq")

    @validate_call
    def __init__(
        self,
        folder_paths: List[DirectoryPath],
        verbose: bool = True,
    ):
        """Initialize the Hadjas2025TDTOptogeneticStimulusInterface.

        Parameters
        ----------
        folder_paths : List[DirectoryPath]
            The TDT block folders of the session, in chronological order.
        verbose : bool, optional
            Whether to print status messages, default = True.
        """
        super().__init__(
            folder_paths=folder_paths,
            verbose=verbose,
        )

    def get_metadata(self) -> DeepDict:
        """Get metadata for the Hadjas2025TDTOptogeneticStimulusInterface.

        Returns
        -------
        DeepDict
            The metadata dictionary for this interface.
        """
        metadata = super().get_metadata()
        return metadata

    def get_metadata_schema(self) -> dict:
        """Get the metadata schema for the Hadjas2025TDTOptogeneticStimulusInterface.

        Returns
        -------
        dict
            The metadata schema for this interface.
        """
        metadata_schema = super().get_metadata_schema()
        return metadata_schema

    def get_events(self) -> dict:
        """Get the epocs of all blocks, with times in seconds from the start of the first block.

        Returns
        -------
        dict
            {epoc name: {"onset": list, "offset": list, "block_name": list}}, with the name of the TDT block folder
            of each event.

        Raises
        ------
        AssertionError
            If the blocks are not in chronological order.
        """
        folder_paths = self.source_data["folder_paths"]
        start_timestamps = [read_tdt_start_timestamp(folder_path) for folder_path in folder_paths]
        assert start_timestamps == sorted(start_timestamps), (
            "Session start times are not in chronological order. Please provide folder paths in chronological order."
        )
        all_events = {}
        for folder_path, start_timestamp in zip(folder_paths, start_timestamps):
            segment_start_time = start_timestamp - start_timestamps[0]
            for stream_name, stream_events in read_tdt_epocs(folder_path).items():
                if stream_name not in all_events:
                    all_events[stream_name] = {"onset": [], "offset": [], "block_name": []}
                all_events[stream_name]["onset"].extend(stream_events["onset"] + segment_start_time)
                all_events[stream_name]["offset"].extend(stream_events["offset"] + segment_start_time)
                all_events[stream_name]["block_name"].extend([Path(folder_path).name] * len(stream_events["onset"]))

        return all_events

    def add_to_nwbfile(
        self,
        nwbfile: NWBFile,
        metadata: dict,
        tdt_stimulus_channel_to_frequency: dict,
    ):
        """Add the optogenetic experiment metadata and the epochs table of the trains to an NWBFile.

        Parameters
        ----------
        nwbfile : pynwb.NWBFile
            The in-memory object to add the data to.
        metadata : dict
            Metadata dictionary with the "Optogenetics" section (including "OptogeneticEpochsTable",
            "power_in_mW", "pulse_length_in_ms" and "excitation_wavelength_in_nm"), the "HED" section and the
            "Devices" and "DeviceModels" registry.
        tdt_stimulus_channel_to_frequency : dict
            Pulse frequency in Hz of each stimulation epoc name of the protocol, e.g. {"H10_": 10.0}
            (epoc_name_to_frequency_in_hz of the session config).

        Raises
        ------
        ValueError
            If none of the epoc names is in the TDT blocks.
        """
        from ndx_hed import HedTags
        from ndx_optogenetics import (
            OptogeneticEpochsTable,
        )

        add_hed_lab_metadata(nwbfile=nwbfile, metadata=metadata)
        # Get or create OptogeneticEpochsTable
        optogenetic_experiment_metadata = get_optogenetic_experiment_metadata(nwbfile=nwbfile, metadata=metadata)
        optogenetic_sites_table = optogenetic_experiment_metadata.optogenetic_sites_table
        # Create stimulation epochs table if it doesn't exist
        opto_epochs_table = OptogeneticEpochsTable(
            **metadata["Optogenetics"]["OptogeneticEpochsTable"],
            target_tables={"optogenetic_sites": optogenetic_sites_table},
        )
        opto_epochs_table.add_column(name="stimulus_frequency", description="Frequency of the stimulation in Hz.")
        opto_epochs_table.add_column(
            name="train_duration",
            description="Duration of the train in the protocol (250ms, 1s, 4s or 16s); the recorded duration is "
            "stop_time - start_time.",
        )
        opto_epochs_table.add_column(name="tdt_block", description="Name of the TDT block folder of the train.")
        opto_epochs_table.add_column(
            name="HED",
            description="HED annotation of the train: its protocol duration and pulse frequency, with "
            "Def/Optogenetic-train defined in the HedLabMetaData of the file (hed_schema).",
            col_cls=HedTags,
        )
        # Populate
        tdt_events = self.get_events()
        if not set(tdt_stimulus_channel_to_frequency) & set(tdt_events):
            raise ValueError(
                f"None of the stimulation epocs {list(tdt_stimulus_channel_to_frequency)} is in the TDT events "
                f"{list(tdt_events)}."
            )
        trains = []  # (start time, stop time, pulse frequency, TDT block) of every train
        for stream_name, stimulus_frequency in tdt_stimulus_channel_to_frequency.items():
            if stream_name not in tdt_events:
                continue
            onsets = np.asarray(tdt_events[stream_name]["onset"], dtype=float)
            offsets = np.asarray(tdt_events[stream_name]["offset"], dtype=float)
            block_names = np.asarray(tdt_events[stream_name]["block_name"])
            # Trains without an offset (recording stopped first), of zero length, or of a duration that is not the
            # protocol's (electrical artifacts, e.g. the 0.54 s events of C2659) are not written
            train_durations = [label_train_duration(duration) for duration in offsets - onsets]
            is_valid = (
                np.isfinite(onsets)
                & np.isfinite(offsets)
                & (offsets > onsets)
                & np.array([train_duration is not None for train_duration in train_durations], dtype=bool)
            )
            if not is_valid.all():
                logger.warning(
                    f"Dropped {np.count_nonzero(~is_valid)} of {is_valid.size} {stream_name} trains without an "
                    f"offset, of zero length or of a duration that is not the protocol's."
                )
            trains.extend(
                (start_time, stop_time, stimulus_frequency, block_name)
                for start_time, stop_time, block_name in zip(onsets[is_valid], offsets[is_valid], block_names[is_valid])
            )
        for start_time, stop_time, stimulus_frequency, block_name in sorted(trains):
            train_duration = label_train_duration(stop_time - start_time)
            number_pulses_per_pulse_train = count_pulses(train_duration, stimulus_frequency)
            opto_epochs_table.add_row(
                start_time=start_time,
                stop_time=stop_time,
                stimulus_frequency=stimulus_frequency,
                train_duration=train_duration,
                tdt_block=str(block_name),
                HED=get_train_hed_annotation(train_duration, stimulus_frequency),
                stimulation_on=True,
                pulse_length_in_ms=metadata["Optogenetics"]["pulse_length_in_ms"],
                period_in_ms=(1 / stimulus_frequency) * 1000,
                number_pulses_per_pulse_train=number_pulses_per_pulse_train,
                number_trains=1,
                intertrain_interval_in_ms=np.nan,  # one train per row, so there is no next train in the row
                power_in_mW=metadata["Optogenetics"]["power_in_mW"],
                wavelength_in_nm=metadata["Optogenetics"]["excitation_wavelength_in_nm"],
                optogenetic_sites=[0],  # assuming single stimulation site for now
            )

        nwbfile.add_time_intervals(opto_epochs_table)

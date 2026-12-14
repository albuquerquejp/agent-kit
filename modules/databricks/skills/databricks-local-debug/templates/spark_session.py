from __future__ import annotations

from databricks.connect import DatabricksSession


def get_spark(profile: str = "{{databricks_profile}}", cluster_id: str | None = None):
    """
    Build a Databricks Connect session from a named CLI profile.

    The profile comes from ``~/.databrickscfg`` (created by ``databricks auth login``), so no host or
    token is passed here. Inside a Databricks notebook the same call returns the notebook's session.

    :param profile: Profile name for the dev workspace.
    :param cluster_id: Cluster to attach to. When omitted, serverless compute is used.
    :returns: A Spark session connected to the workspace.
    """
    builder = DatabricksSession.builder.profile(profile)
    if cluster_id is None:
        builder = builder.serverless(True)
    else:
        builder = builder.clusterId(cluster_id)
    return builder.getOrCreate()

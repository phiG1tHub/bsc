"""PyCharm profiling entry point for the minimal agent.

Select the ``Profile minimal_agent`` run configuration in PyCharm, then use
Run > Profile.  Arguments are forwarded unchanged because the agent
reads them directly from ``sys.argv``.
"""

from clause_selection.agent.server import main

if __name__ == "__main__":
    main()

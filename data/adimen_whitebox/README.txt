AdimenSUMO v2.6
===============

Ontology source files are availabe at E-KIFtoFOF folder:

	- merge.kif
	- milo.kif

These files are the result of several transformations performed on the original
SUMO files. Changes are documented in the same files.

In addition, we provide some necessary definitions in the same folder:

	- predefinitions.kif

Finally, we also provide a benchmark:

	- goals.kif (manually created goals)
	- multipleMapping.kif (black-box tests)
	- equalEvent.kif (black-box tests)
	- subclassEvent.kif (black-box tests)
	- commonSubclassEvent.kif (black-box tests)
	- antonymPattern1.kif (black-box tests)
	- antonymPattern2.kif (black-box tests)
	- antonymPattern3.kif (black-box tests)
	- agentRelation.kif (black-box tests)
	- instrumentRelation.kif (black-box tests)
	- resultRelation.kif (black-box tests)
	- negatedMultipleMapping.kif (black-box tests)
	- negatedEqualEvent.kif (black-box tests)
	- negatedSubclassEvent.kif (black-box tests)
	- negatedCommonSubclassEvent.kif (black-box tests)
	- negatedAntonymPattern1.kif (black-box tests)
	- negatedAntonymPattern2.kif (black-box tests)
	- negatedAntonymPattern3.kif (black-box tests)
	- negatedAgentRelation.kif (black-box tests)
	- negatedInstrumentRelation.kif (black-box tests)
	- negatedResultRelation (black-box tests)

In order to use Adimen-SUMO with ATP systems, just use the following command to
compile the ontology (we already provide the result of the compilation in this
package):

	swipl -f E-KIFtoFOF.pl -g 'main, halt'	(in E-KIFtoFOF folder)

As result of the compilation, 3 folders are created in E-KIFtoFOF:

	- Axioms: it contains all the ontology compiled files (prepared for
		ATP systems).
	- Goals: it contains the compiles goals.
	- Runs: it contains some scripts for the automatic execution of goals.
		Further, it also contains initTests.sh scripts for combining all
		the ontology files for ATPs in a single file.

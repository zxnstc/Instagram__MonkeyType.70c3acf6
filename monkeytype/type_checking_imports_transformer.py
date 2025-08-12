# Copyright (c) 2017-present, Facebook, Inc.
# All rights reserved.
#
# This source code is licensed under the BSD-style license found in the
# LICENSE file in the root directory of this source tree.
from typing import List, Tuple, Union, cast

import libcst
from libcst import (
    BaseCompoundStatement,
    BaseSmallStatement,
    BaseSuite,
    CSTTransformer,
    FlattenSentinel,
    Import,
    ImportFrom,
    ImportStar,
    MaybeSentinel,
    Module,
    RemovalSentinel,
    RemoveFromParent,
    SimpleStatementLine,
)
from libcst.codemod import CodemodContext, ContextAwareTransformer
from libcst.codemod.visitors import AddImportsVisitor, GatherImportsVisitor, ImportItem
from libcst.helpers import get_absolute_module_from_package_for_import


class MoveImportsToTypeCheckingBlockVisitor(ContextAwareTransformer):
    CONTEXT_KEY = 'MoveImportsToTypeCheckingBlockVisitor'
    
    def __init__(self, context: CodemodContext) -> None:
        super().__init__(context)
        self.import_items_to_be_moved = []

    @staticmethod
    def store_imports_in_context(context: CodemodContext, import_items_to_be_moved: List[ImportItem]) -> None:
        context.scratch[MoveImportsToTypeCheckingBlockVisitor.CONTEXT_KEY] = import_items_to_be_moved

    @staticmethod
    def _add_type_checking_import(source_module: Module) -> Module:
        typing_import = libcst.ImportFrom(module=libcst.Name(value="typing"), names=[libcst.ImportAlias(name=libcst.Name(value="TYPE_CHECKING"))])
        return source_module.with_changes(
            body=[libcst.SimpleStatementLine([typing_import])] + source_module.body
        )

    def _remove_imports(self, tree: Module) -> Module:
        remove_transformer = RemoveImportsTransformer(self.import_items_to_be_moved)
        return tree.visit(remove_transformer)

    def _get_import_module(self) -> Module:
        imports = [libcst.Import(names=[libcst.ImportAlias(name=libcst.Name(item.module_name))]) for item in self.import_items_to_be_moved]
        return libcst.Module(body=[libcst.SimpleStatementLine([imp]) for imp in imports])

    @staticmethod
    def _replace_pass_with_imports(placeholder_module: Module, import_module: Module) -> Module:
        return placeholder_module.with_changes(body=import_module.body)

    def _split_module(self, module: Module) -> Tuple[List[Union[SimpleStatementLine, BaseCompoundStatement]], List[Union[SimpleStatementLine, BaseCompoundStatement]]]:
        before_imports = []
        after_imports = []
        found_non_import = False
        for item in module.body:
            if isinstance(item, SimpleStatementLine) and isinstance(item.body[0], (Import, ImportFrom)):
                before_imports.append(item)
            else:
                found_non_import = True
                after_imports.append(item)
        
        if found_non_import:
            return (before_imports, after_imports)
        return (module.body, [])

    def _add_if_type_checking_block(self, module: Module) -> Module:
        type_checking_block_module = self._get_import_module().body
        if_statement = libcst.If(
            test=libcst.Name(value="typing.TYPE_CHECKING"),
            body=libcst.IndentedBlock(body=type_checking_block_module)
        )
        return module.with_changes(body=module.body + [if_statement])

    @staticmethod
    def _remove_typing_module(import_item_list: List[ImportItem]) -> List[ImportItem]:
        return [item for item in import_item_list if item.module_name != "typing"]

    def transform_module_impl(self, tree: Module) -> Module:
        imports_to_move = self.context.scratch.get(MoveImportsToTypeCheckingBlockVisitor.CONTEXT_KEY, [])
        self.import_items_to_be_moved = self._remove_typing_module(imports_to_move)
        
        module_without_imports = self._remove_imports(tree)
        module_with_if_block = self._add_if_type_checking_block(module_without_imports)
        return self._add_type_checking_import(module_with_if_block)


class RemoveImportsTransformer(CSTTransformer):
    def __init__(
        self,
        import_items_to_be_removed: List[ImportItem],
    ) -> None:
        super().__init__()
        self.import_items_to_be_removed = import_items_to_be_removed

    def leave_Import(
        self, original_node: Import, updated_node: Import
    ) -> Union[
        BaseSmallStatement, FlattenSentinel[BaseSmallStatement], RemovalSentinel
    ]:
        names_to_keep = []
        for name in updated_node.names:
            module_name = name.evaluated_name
            found = False
            for import_item in self.import_items_to_be_removed:
                if import_item.module_name == module_name:
                    found = True
                    break
            if not found:
                names_to_keep.append(name.with_changes(comma=MaybeSentinel.DEFAULT))

        if not names_to_keep:
            return RemoveFromParent()
        else:
            return updated_node.with_changes(names=names_to_keep)

    def leave_ImportFrom(
        self, original_node: ImportFrom, updated_node: ImportFrom
    ) -> Union[
        BaseSmallStatement, FlattenSentinel[BaseSmallStatement], RemovalSentinel
    ]:
        if isinstance(updated_node.names, ImportStar):
            return updated_node

        names_to_keep = []
        module_name = get_absolute_module_from_package_for_import(None, updated_node)
        for name in updated_node.names:
            name_value = name.name.value
            found = False
            for import_item in self.import_items_to_be_removed:
                if (
                    import_item.module_name == module_name
                    and import_item.obj_name == name_value
                ):
                    found = True
                    break
            if not found:
                names_to_keep.append(name.with_changes(comma=MaybeSentinel.DEFAULT))

        if not names_to_keep:
            return RemoveFromParent()
        else:
            return updated_node.with_changes(names=names_to_keep)
